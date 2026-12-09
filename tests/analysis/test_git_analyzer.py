import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testrepair.analysis.git_analyzer import GitAnalyzer
from testrepair.cli import main


def git(root: Path, *args: str) -> str:
    result = subprocess.run([
        "git", "-C", str(root), "-c", f"core.hooksPath={os.devnull}",
        "-c", "commit.gpgsign=false", *args,
    ], check=True, capture_output=True, timeout=10)
    return result.stdout.decode("utf-8").strip()


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "Projet Python & Café (local)"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "TestRepair Fixture")
    git(root, "config", "user.email", "testrepair@example.test")
    git(root, "config", "core.autocrlf", "false")
    write(root, "pyproject.toml", '[project]\nname = "external-fixture"\n[tool.pytest.ini_options]\n')
    write(root, "src/app café.py", "VALUE = 1\n")
    write(root, "tests/test_app.py", "def test_app(): assert True\n")
    write(root, ".gitignore", ".env\n.venv/\n")
    git(root, "add", "--", ".")
    git(root, "commit", "-qm", "Initial external project")
    return root


def files_on_disk(root):
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*") if path.is_file()
    }


def test_clean_repository_reports_branch_head_and_initial_commit(repository):
    head = git(repository, "rev-parse", "HEAD")
    data = GitAnalyzer().inspect(repository)
    assert data.status == "ready"
    assert data.repository_root == str(repository)
    assert data.branch == "main" and data.current_commit == head
    assert data.working_tree_status == "clean"
    assert data.comparison.status == "unavailable"
    assert [item.commit for item in data.recent_commits] == [head]


def test_modified_staged_untracked_and_ignored_files_are_preserved(repository):
    write(repository, "src/app café.py", "VALUE = 2\n")
    write(repository, "tests/test_app.py", "def test_app(): assert 1 == 1\n")
    git(repository, "add", "--", "tests/test_app.py")
    write(repository, "notes & essais.py", "LOCAL = True\n")
    write(repository, ".env", "PRIVATE = ignored-fixture-value\n")
    write(repository, ".venv/state.txt", "ignored")
    original = files_on_disk(repository)

    data = GitAnalyzer().inspect(repository)

    assert data.working_tree_status == "dirty"
    assert [(item.path, item.index_status, item.worktree_status) for item in data.local_changes] == [
        ("src/app café.py", " ", "M"), ("tests/test_app.py", "M", " "),
    ]
    assert data.untracked_files == ["notes & essais.py"]
    assert set(data.ignored_files) == {".env", ".venv/"}
    assert files_on_disk(repository) == original


def test_two_commits_include_safe_hunks_and_preserve_names(repository):
    base = git(repository, "rev-parse", "HEAD")
    write(repository, "src/app café.py", "VALUE = 20\n")
    write(repository, "pyproject.toml", """[project]
name = "external-fixture"
[tool.custom-config]
unlabelled = "fixture-config-private-content-8345"
""")
    write(repository, "src/settings.py", "UNLABELLED = 'private-settings-content-1765'\n")
    git(repository, "add", "--", ".")
    git(repository, "commit", "-qm", "Update code and config")
    head = git(repository, "rev-parse", "HEAD")

    data = GitAnalyzer().inspect(repository, base=base, head="main")
    assert data.comparison.status == "available" and data.working_tree_status == "clean"
    assert (data.comparison.base_ref, data.comparison.head_ref) == (base, head)
    assert [commit.commit for commit in data.recent_commits] == [head, base]
    changes = {item.path: item for item in data.comparison.changed_files}
    app = changes["src/app café.py"]
    hunk, = app.hunks
    assert (hunk.old_start, hunk.old_count, hunk.new_start, hunk.new_count) == (1, 1, 1, 1)
    assert hunk.lines == ["-VALUE = 1", "+VALUE = 20"]
    for name in ("pyproject.toml", "src/settings.py"):
        assert changes[name].content_omitted
        assert changes[name].hunks and changes[name].hunks[0].lines == []
    assert "fixture-config-private-content" not in repr(data)
    assert "private-settings-content" not in repr(data)


def test_rename_and_subdirectory_limit(repository):
    write(repository, "src/incomplete.py", "SOURCE = 'three'\n")
    git(repository, "add", "--", "src/incomplete.py")
    git(repository, "commit", "-qm", "Add a new file")
    git(repository, "mv", "--", "src/app café.py", "src/renamed.py")
    write(repository, "outside.py", "OUTSIDE = True\n")
    git(repository, "add", "--", "outside.py")
    git(repository, "commit", "-qm", "Rename file and update outside the requested folder")
    data = GitAnalyzer().inspect(repository / "src")
    assert data.project_subdirectory == "src"
    change, = data.comparison.changed_files
    assert (change.status, change.old_path, change.path) == ("R100", "src/app café.py", "src/renamed.py")


def test_working_tree_supports_normal_global_config_and_neutralizes_helpers(repository, tmp_path, monkeypatch):
    global_config = tmp_path / "custom-gitconfig"
    global_ignore = write(tmp_path, "global-ignore", "local-only.txt\n")
    git(repository, "config", "--file", str(global_config), "core.excludesFile", str(global_ignore))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    write(repository, "local-only.txt", "ignored by global Git config\n")
    git(repository, "config", "core.fsmonitor", "testrepair-fixture-fsmonitor-not-installed")
    git(repository, "config", "filter.fixture.process", "testrepair-fixture-filter-not-installed")
    git(repository, "config", "filter.fixture.required", "true")
    write(repository, ".gitattributes", "*.py filter=fixture\n")
    write(repository, "src/app café.py", "VALUE = 3\n")

    data = GitAnalyzer().inspect(repository)
    assert data.status == "ready" and data.working_tree_status == "dirty"
    assert "local-only.txt" in data.ignored_files
    assert any(entry.path == "src/app café.py" for entry in data.local_changes)
    assert "testrepair-fixture-filter-not-installed" not in repr(data)


def test_non_git_project_is_still_recorded(tmp_path, capsys, monkeypatch):
    target = tmp_path / "no repository"
    write(target, "requirements.txt", "pytest\n")
    # Some hosts place the temporary directory under a Git-managed home directory.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    storage = tmp_path / "history"
    assert main(["inspect", str(target), "--storage-dir", str(storage)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["analysis_id"] and data["project"]["language"] == "python"
    result = data["git"]
    assert result["is_repository"] is False
    assert result["comparison"]["status"] == "unavailable"
    assert result["confidence_reduced"]
    assert (storage / "testrepair.db").exists()


def test_invalid_and_unborn_git_repositories_are_distinguished(tmp_path):
    broken = tmp_path / "broken"
    write(broken, ".git", "invalid Git marker\n")
    write(broken, "app.py", "print(0)\n")
    incomplete = GitAnalyzer().inspect(broken)
    assert incomplete.status == "invalid" and incomplete.current_commit is None
    assert incomplete.working_tree_status == "unknown" and incomplete.confidence_reduced

    unborn = tmp_path / "unborn"
    write(unborn, "app.py", "print(0)\n")
    git(unborn, "init", "-q", "-b", "main")
    new = GitAnalyzer().inspect(unborn)
    assert new.status == "unborn" and new.current_commit is None and new.branch == "main"
    assert new.working_tree_status == "dirty"
    assert new.untracked_files == ["app.py"]


def test_ref_errors_and_storage_inside_repo_fail_without_writing(repository, tmp_path, capsys):
    store = tmp_path / "not-created"
    assert main(["inspect", str(repository), "--base", "missing-commit", "--storage-dir", str(store)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["analysis_id"] is None and data["git"]["comparison"]["status"] == "invalid_reference"
    assert not store.exists()

    nested = repository / "testrepair-future-data"
    assert main(["inspect", str(repository / "src"), "--storage-dir", str(nested)]) == 1
    assert "outside the inspected project" in capsys.readouterr().err
    assert not nested.exists()


def test_external_cli_from_another_directory_persists_detection_and_git(repository, tmp_path):
    base = git(repository, "rev-parse", "HEAD")
    write(repository, "src/app café.py", "VALUE = 4\n")
    git(repository, "add", "--", "src")
    git(repository, "commit", "-qm", "Prepared revision")
    head = git(repository, "rev-parse", "HEAD")
    write(repository, "src/app café.py", "VALUE = 999\n")
    write(repository, "local.txt", "Untracked content\n")
    original = files_on_disk(repository)
    storage = tmp_path / "outside storage"
    cli = [sys.executable, "-B", "-m", "testrepair.cli"]
    result = subprocess.check_output(
        cli + ["inspect", str(repository), "--base", base, "--head", head, "--storage-dir", str(storage)],
        cwd=tmp_path, timeout=30,
    )
    output = json.loads(result)
    analysis_id = output["analysis_id"]
    saved = json.loads(subprocess.check_output(
        cli + ["show", analysis_id, "--storage-dir", str(storage)], cwd=tmp_path, timeout=30,
    ))
    assert saved["origin"] == "external" and saved["status"] == "pending"
    assert saved["base_ref"] == base and saved["head_ref"] == head
    assert saved["working_tree_status"] == "dirty"
    assert saved["project"]["local_path"] == str(repository)
    assert saved["project"]["framework"] == "pytest"
    assert saved["options"]["project"] == output["project"]
    assert saved["options"]["git"] == output["git"]
    assert "VALUE = 999" not in result.decode()
    assert saved["test_executions"] == []
    assert files_on_disk(repository) == original
