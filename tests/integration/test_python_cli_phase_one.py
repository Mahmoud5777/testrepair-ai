"""Check the Python CLI from independent project directories and saved history."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from testrepair import doctor
from testrepair.ai import http_transport
from testrepair.cli import main
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.git_diff import git_environment


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def hashes(root):
    return {path.relative_to(root): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def cli(tmp_path, monkeypatch):
    caller = tmp_path / "separate working directory"
    caller.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "")

    def run(*arguments, code=0, parse=True):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "testrepair.cli", *map(str, arguments)],
            cwd=caller, capture_output=True, encoding="utf-8", timeout=45,
        )
        assert result.returncode == code, result.stderr
        return json.loads(result.stdout) if parse else result.stdout

    return run


def test_doctor_checks_local_configuration_and_reads_storage_without_writing(tmp_path, monkeypatch, capsys):
    project = tmp_path / "trusted project"
    write(project, "pytest.ini", "[pytest]\n")
    write(project, "conftest.py", "raise RuntimeError('doctor must not import project code')\n")
    original = hashes(project)
    storage = tmp_path / "new store"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("TESTREPAIR_GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fixture_private_value_for_doctor")
    monkeypatch.setattr(doctor, "_docker_path", lambda _: None)

    def unexpected_http(*_args, **_kwargs):
        pytest.fail("doctor attempted an HTTP request")

    monkeypatch.setattr(http_transport, "open_request", unexpected_http)
    cmd = ["doctor", str(project), "--storage-dir", str(storage)]
    assert main([*cmd, "--json"]) == 0
    output = capsys.readouterr().out
    checks = json.loads(output)["checks"]
    assert "gsk_fixture_private_value_for_doctor" not in output
    assert checks["sqlite"]["status"] == checks["artifacts"]["status"] == "NOT CONFIGURED"
    assert checks["project_detection"]["language"] == "python"
    assert checks["python"]["status"] == checks["pytest"]["status"] == checks["dependencies"]["status"] == "OK"
    assert checks["docker"]["container_execution_available"] is False
    assert checks["providers"]["providers"]["groq"]["status"] == "OK"
    assert checks["providers"]["providers"]["groq"]["connectivity"] == "not_checked"
    assert not storage.exists()

    with AnalysisStore(storage) as store:
        store.create_analysis(project)
    before = hashes(storage)
    assert main(cmd) == 0
    output = capsys.readouterr().out
    assert "The TestRepair database was read successfully." in output
    assert "Connectivity was not tested." in output
    assert "gsk_fixture_private_value_for_doctor" not in output
    assert hashes(storage) == before

    (storage / "testrepair.db").write_bytes(b"this is not a SQLite file")
    before = hashes(storage)
    assert main([*cmd, "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["checks"]["sqlite"]["status"] == "ERROR"
    assert hashes(storage) == before
    assert hashes(project) == original


def test_doctor_reports_docker_without_querying_a_remote_endpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid:2376")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)

    def docker_version(*_args, **_kwargs):
        pytest.fail("doctor contacted a remote Docker daemon")

    monkeypatch.setattr(doctor, "_command", docker_version)
    check = doctor._docker(tmp_path / "docker")
    assert check["status"] == "WARNING"
    assert check["container_execution_available"] is False
    assert "example.invalid" not in check["detail"]


def test_history_filters_and_pages_saved_analyses(tmp_path, cli):
    project = tmp_path / "Pricing % fixture"
    storage = tmp_path / "history storage"
    with AnalysisStore(storage) as store:
        first = store.create_analysis(project, status="completed")
        second = store.create_analysis(project, status="completed")
        pending = store.create_analysis(project)
        store.create_analysis(tmp_path / "Pricing fixture", status="completed")
        store.create_analysis(project, status="completed", origin="benchmark")
    common = ("history", "--storage-dir", storage, "--project", "pricing %", "--origin", "external", "--json")
    rows = cli(*common, "--order", "oldest")
    assert [row["id"] for row in rows] == [first, second, pending]
    assert rows[0]["project"]["local_path"] == str(project)
    assert rows[0]["created_at"].endswith("+00:00")
    assert rows[0]["execution_status"] is rows[0]["patch_status"] is rows[0]["validation_status"] is None
    page = cli(*common, "--status", "completed", "--order", "newest", "--limit", 1, "--offset", 1)
    assert [row["id"] for row in page] == [first]
    assert cli(*common, "--offset", 3) == []


def markdown_section(text, title):
    section = text.split(f"## {title}\n\n", 1)[1]
    return json.loads(section.split("\n", 1)[1].split("\n```", 1)[0])


def test_healthy_non_git_project_can_be_reopened_and_exported(tmp_path, cli):
    project = tmp_path / "Pricing outside Git"
    storage = tmp_path / "saved results"
    write(project, "pyproject.toml",
          '[tool.pytest.ini_options]\npythonpath = ["library"]\ntestpaths = ["quality checks"]\n')
    write(project, "library/pricing.py", "def rate():\n    return 5\n")
    write(project, "quality checks/test_pricing.py",
          "from pathlib import Path\nfrom pricing import rate\n\n"
          "def test_rate():\n    assert rate() == 5\n    Path('pytest marker').touch()\n")
    write(project, "README.md", "# Requirements\n\n- `pricing.rate()` must return `5`.\n")
    original = hashes(project)

    assert cli("detect", project)["language"] == "python"
    inspected = cli("inspect", project, "--storage-dir", storage)
    assert inspected["git"]["is_repository"] is False
    assert inspected["git"]["confidence_reduced"]
    run = cli("analyze", project, "--python", sys.executable, "--storage-dir", storage)
    assert run["technical_status"] == "tests_passed" and run["passed"] == 1
    assert run["workspace"]["repository_type"] == "non_git"
    assert Path(run["workspace"]["path"]) != project
    analysis = run["analysis_id"]

    rows = cli("history", "--storage-dir", storage, "--json")
    assert [(row["id"], row["execution_status"]) for row in rows] == [
        (analysis, "passed"), (inspected["analysis_id"], None),
    ]
    assert rows[0]["diagnostic_status"] == "no_failures"
    saved = cli("show", analysis, "--storage-dir", storage)
    report = cli("report", analysis, "--storage-dir", storage)
    assert report["analysis_id"] == analysis
    assert report["project"] == saved["project"]
    assert report["executions"] == saved["test_executions"]
    assert len(report["executions"][0]["test_cases"]) == 1 and report["executions"][0]["command"]
    assert report["diagnosis"]["diagnostic_status"] == "no_failures"
    assert report["diagnosis"]["requirements"]["items"]
    assert report["git"]["confidence_reduced"] and report["warnings"]
    assert report["patch"] is None and report["llm_calls"] == []
    assert report["validation"]["status"] == "not_run"
    assert all(artifact["status"] == "available" for artifact in report["artifacts"])

    output = tmp_path / "exported reports"
    cli("report", analysis, "--storage-dir", storage, "--output-dir", output)
    assert json.loads((output / "report.json").read_text("utf-8")) == report
    markdown = (output / "report.md").read_text("utf-8")
    assert markdown == cli("report", analysis, "--storage-dir", storage, "--format", "markdown", parse=False)
    assert analysis in markdown
    assert markdown_section(markdown, "Projet") == report["project"]
    assert markdown_section(markdown, "Exécutions") == report["executions"]
    assert markdown_section(markdown, "Diagnostic et preuves")["status"] == report["diagnosis"]["diagnostic_status"]
    assert markdown_section(markdown, "Artefacts") == report["artifacts"]
    assert all(message in markdown for message in report["warnings"] + report["limitations"])
    assert {file.name for file in output.iterdir()} == {"report.md", "report.json", "diagnosis.json", "validation.json"}
    assert hashes(project) == original


def test_analyze_uses_modified_and_untracked_files_without_changing_the_repository(tmp_path, cli):
    project = tmp_path / "dirty Git project"
    storage = tmp_path / "snapshot storage"
    write(project, "pytest.ini", "[pytest]\npythonpath = .\n")
    write(project, "pricing.py", "RATE = 1\n")
    write(project, "test_pricing.py",
          "from pathlib import Path\nimport pricing\n\n"
          "def test_state():\n    assert pricing.RATE == int(Path('local rate.txt').read_text())\n")

    def git(*arguments):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(project), "-c", "user.name=Fixture",
             "-c", "user.email=fixture@example.invalid", "-c", "core.autocrlf=false", *arguments],
            env=git_environment(project), text=True, timeout=15,
        ).strip()

    git("init", "--quiet", "--template=")
    git("add", "--all")
    git("commit", "-qm", "Initial fixture")
    write(project, "pricing.py", "RATE = 3\n")
    write(project, "local rate.txt", "3")
    original = hashes(project)
    status = git("status", "--porcelain", "--untracked-files=all")

    run = cli("analyze", project, "--python", sys.executable, "--storage-dir", storage)
    assert run["technical_status"] == "tests_passed" and run["passed"] == 1
    report = cli("report", run["analysis_id"], "--storage-dir", storage)
    assert report["workspace"]["repository_type"] == "git"
    assert report["git"]["working_tree_status"] == "dirty"
    assert report["git"]["current_commit"] == git("rev-parse", "HEAD")
    assert any(change["path"] == "pricing.py" for change in report["git"]["local_changes"])
    assert report["git"]["untracked_files"] == ["local rate.txt"]
    assert git("status", "--porcelain", "--untracked-files=all") == status
    assert hashes(project) == original
