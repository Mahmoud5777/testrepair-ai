"""Trace independent, real pytest executions to the revisions observed before each copy."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testrepair.analysis.diagnostic_inputs import INPUTS_FILENAME
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.cli import main
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.external_runner import ExternalTestRunner
from testrepair.pipeline.git_diff import git_environment


def write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8", newline="\n")


def git(root, *args):
    environment = git_environment(root) | {
        "GIT_AUTHOR_DATE": "2026-01-02T10:00:00+00:00", "GIT_COMMITTER_DATE": "2026-01-02T10:00:00+00:00",
    }
    return subprocess.check_output(
        ["git", "-C", str(root), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", f"core.hooksPath={os.devnull}", "-c", "core.autocrlf=false", *args],
        encoding="utf-8", env=environment, timeout=15,
    ).strip()


def commit(project, message):
    git(project, "add", "--all")
    git(project, "commit", "-qm", message)
    return git(project, "rev-parse", "HEAD")


@pytest.fixture
def python_project(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    project = tmp_path / "Projet indépendant + preuves"
    write(project, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["quality checks"]\npythonpath = ["logic"]\n')
    write(project, "quality checks/test_behavior.py",
          "from counter import increment\n\n"
          "def test_count():\n"
          "    assert increment(5) == 6\n")
    write(project, "logic/counter.py", "def increment(count):\n    return count + 1\n")
    write(project, "product notes/spec.md", "# Expected behavior\n\n- Increment must add one to the count.\n")
    storage = tmp_path / "history"
    return project, storage


def run_copy(project, storage):
    return ExternalTestRunner().run(
        project, workspace_mode="copy", python=Path(sys.executable), persist=True,
        storage_dir=storage, timeout=25, requirements_globs=("product notes/**/*.md",),
    )


@pytest.mark.parametrize("variant", ["regression", "stable", "updated_requirement", "dirty"])
def test_comparison_uses_real_revisions_test_results_and_diff(variant, python_project, capsys):
    project, storage = python_project
    git(project, "init", "-q", "-b", "main", "--template=")
    base_commit = commit(project, "Base")
    base = run_copy(project, storage)
    assert base["technical_status"] == "tests_passed"
    assert base["workspace"]["cleanup_status"] == "removed"
    increment = 2 if variant in {"regression", "updated_requirement"} else 1
    write(project, "logic/counter.py", f"def increment(count):\n    return count + {increment}  # optimized\n")
    if variant == "updated_requirement":
        write(project, "product notes/spec.md", "# Expected behavior\n\n- Increment must add two to the count.\n")
        checks = project / "quality checks/test_behavior.py"
        write(project, "quality checks/test_behavior.py",
              checks.read_text(encoding="utf-8") + "\ndef test_updated_count():\n    assert increment(5) == 7\n")
    head_commit = commit(project, "Head")
    if variant == "dirty":
        write(project, "logic/counter.py", "def increment(count):\n    return count + 3\n")
        write(project, "untracked.txt", "Uncommitted user input")
    status_before = git(project, "status", "--porcelain=v1")
    source_before = (project / "logic/counter.py").read_bytes()
    head = run_copy(project, storage)
    assert head["technical_status"] == ("tests_passed" if variant == "stable" else "tests_failed")
    assert head["workspace"]["cleanup_status"] == "removed"

    # The CLI opens the history from disk after both runners have closed their stores.
    code = main(["diagnose", head["analysis_id"], "--base-analysis-id", base["analysis_id"],
                 "--storage-dir", str(storage)])
    streams = capsys.readouterr()
    assert code == 0, streams.err
    report = json.loads(streams.out)
    comparison = report["comparison"]
    assert report["requirements"]["items"][0]["relative_path"] == "product notes/spec.md"
    with AnalysisStore(storage) as store:
        saved_base = store.get_analysis(base["analysis_id"])
        saved_head = store.get_analysis(head["analysis_id"])
        assert DiagnosticService(store).report(head["analysis_id"]) == report
    base_execution, = saved_base["test_executions"]
    head_execution, = saved_head["test_executions"]
    if variant == "dirty":
        assert comparison["status"] == "unavailable" and comparison["reason"] == "dirty_working_tree"
        contract = report["diagnostics"][0]["contract"]
        assert contract["examined_state"]["working_tree_status"] == "dirty"
        assert contract["business_category"] == "uncertain"
    else:
        assert comparison["status"] == "available"
        assert comparison["base"]["execution_id"] == base_execution["id"]
        assert comparison["head"]["execution_id"] == head_execution["id"]
        assert comparison["base"]["commit"] == base_commit and comparison["head"]["commit"] == head_commit
        assert comparison["diff"]["base_ref"] == base_commit and comparison["diff"]["head_ref"] == head_commit
        change = next(item for item in comparison["diff"]["changed_files"] if item["path"] == "logic/counter.py")
        assert change["hunks"] and any("return count + " in line for line in change["hunks"][0]["lines"])
        observed, = comparison["observations"]
        assert observed["base_result_id"] == base_execution["test_cases"][0]["id"]
        assert observed["head_result_id"] == head_execution["test_cases"][0]["id"]
        assert (observed["base_status"], observed["head_status"]) == (
            "passed", "passed" if variant == "stable" else "failed",
        )
        delta = comparison["requirements_changes"]
        assert bool(delta["added"] and delta["removed"]) == (variant == "updated_requirement")
        if variant == "updated_requirement":
            assert "add one" in delta["removed"][0]["text"] and "add two" in delta["added"][0]["text"]
            assert {test["name"]: test["status"] for test in head_execution["test_cases"]} == {
                "test_count": "failed", "test_updated_count": "passed",
            }
        if variant != "stable":
            diagnostic, = report["diagnostics"]
            contract = diagnostic["contract"]
            proof = next(entry for entry in diagnostic["evidence"] if entry["id"] == observed["id"])
            assert proof["base"]["execution_id"] == base_execution["id"]
            assert proof["head"]["execution_id"] == head_execution["id"]
            assert observed["id"] in contract["evidence_ids"]
            assert contract["examined_state"]["commit"] == head_commit
            assert contract["business_category"] == "uncertain"
    assert git(project, "status", "--porcelain=v1") == status_before
    assert git(project, "rev-parse", "HEAD") == head_commit
    assert (project / "logic/counter.py").read_bytes() == source_before

    if variant == "regression":
        with AnalysisStore(storage) as store:
            service = DiagnosticService(store)
            single = service.diagnose(head["analysis_id"])
            assert single["comparison"]["reason"] == "missing_base_execution"
            assert single["diagnostics"][0]["contract"]["business_category"] == "uncertain"
            base_artifact = next(item for item in saved_base["artifacts"] if item["filename"] == INPUTS_FILENAME)
            (storage / base_artifact["relative_path"]).write_text("tampered", encoding="utf-8")
            unavailable = service.diagnose(head["analysis_id"], base_analysis_id=base["analysis_id"])
            assert unavailable["comparison"]["reason"] == "comparison_evidence_unavailable"
            assert unavailable["diagnostics"][0]["contract"]["business_category"] == "uncertain"


def test_non_git_run_keeps_captured_requirements_and_reports_missing_git(python_project):
    project, storage = python_project
    docs = project / "product notes/spec.md"
    original = docs.read_bytes()
    write(project, "quality checks/test_behavior.py",
          "from pathlib import Path\n"
          "def test_count():\n"
          "    Path('product notes/spec.md').write_text('changed by a test', encoding='utf-8')\n"
          "    assert False\n")
    result = run_copy(project, storage)
    assert result["technical_status"] == "tests_failed"
    write(project, "product notes/spec.md", "# Expected behavior\n\n- Later edits shall not affect historical evidence.\n")
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store).diagnose(result["analysis_id"])
    item, = report["requirements"]["items"]
    assert item["text"].encode() in original
    assert report["comparison"]["reason"] == "missing_git_history"
    assert report["diagnostics"][0]["contract"]["business_category"] == "uncertain"


def test_no_documentation_does_not_block_execution_or_diagnosis(python_project, capsys):
    project, storage = python_project
    (project / "product notes/spec.md").unlink()
    write(project, "logic/counter.py", "def increment(count):\n    return count + 2\n")
    code = main(["run-project", str(project), "--workspace", "copy", "--diagnose", "--storage-dir", str(storage),
                 "--python", sys.executable, "--requirements-glob", "product notes/**/*.md"])
    result = json.loads(capsys.readouterr().out)
    assert code == 1 and result["technical_status"] == "tests_failed"
    report = result["diagnostic_report"]
    assert report["requirements"]["status"] == "unavailable" and report["requirements"]["items"] == []
    contract = report["diagnostics"][0]["contract"]
    assert contract["business_category"] == "uncertain"
    assert any("Aucune exigence métier" in item for item in contract["limitations"])
