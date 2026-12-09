"""Exercise repairs on real pytest executions outside the TestRepair repository."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from testrepair.ai.fake_provider import FakeProvider
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.cli import main
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.external_process import child_environment
from testrepair.pipeline.external_runner import ExternalTestRunner
from testrepair.pipeline.git_diff import git_environment
from testrepair.pipeline.patch_guard import canonical_diff
from testrepair.repair.reporting import export_patch, export_report, render_markdown, repair_report
from testrepair.repair.service import RepairService


def write(project, relative, content):
    file = project / relative
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8", newline="\n")


@pytest.fixture
def external(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    project = tmp_path / "Calcul externe Café"
    write(project, "pytest.ini", "[pytest]\npythonpath = implementation\ntestpaths = quality checks\n")
    write(project, "implementation/fees.py", "def rate():\n    return 1\n")
    write(project, "quality checks/test_fees.py", "from fees import rate\n\ndef test_rate():\n    assert rate() == 2\n")
    write(project, "README.md", "# Requirements\n\n- `fees.rate()` must return `2`.\n")
    return project, tmp_path / "separate storage"


def run(project, storage, **options):
    return ExternalTestRunner().run(
        project, workspace_mode="copy", persist=True, storage_dir=storage, python=Path(sys.executable), timeout=25, **options,
    )


def diagnose_run(project, storage, *, base_analysis_id=None, **options):
    run_result = run(project, storage, **options)
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store).diagnose(run_result["analysis_id"], base_analysis_id=base_analysis_id)
    return run_result["analysis_id"], report


def hashes(project):
    return {file.relative_to(project).as_posix(): sha256(file.read_bytes()).hexdigest()
            for file in project.rglob("*") if file.is_file()}


def test_review_requires_explicit_approval_and_remembers_rejection(external):
    project, storage = external
    analysis, report = diagnose_run(project, storage)
    assert report["business_categories"] == {"bug_probable": 1}
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        assert patch["patch_type"] == "source_patch"
        assert patch["review_status"] == "pending_review"
        assert patch["files"] == ["implementation/fees.py"]
        assert "-    return 1\n+    return 2\n" in patch["diff"]
        output = export_patch(store, patch["id"], storage.parent / "export folder" / "exported.patch")
        assert output.read_bytes().decode("utf-8") == patch["diff"]
        with pytest.raises(ValueError, match="outside the original"):
            export_patch(store, patch["id"], project / "cannot-create.patch")
        rejected = repair.review(patch["id"], approve=False, note="Fixture review")
        assert rejected["review_status"] == "rejected"
        with pytest.raises(ValueError, match="explicit approval"):
            repair.apply(patch["id"])
        with pytest.raises(ValueError, match="current state"):
            repair.review(patch["id"], approve=True)
    with AnalysisStore(storage) as store:
        saved = RepairService(store).show(patch["id"])
        assert saved["diff"] == patch["diff"]
        assert saved["details"]["review"]["note"] == "Fixture review"
        assert saved["details"]["target"]["diagnosis_id"] == report["diagnostics"][0]["diagnostic_id"]
    assert (project / "implementation/fees.py").read_text() == "def rate():\n    return 1\n"
    assert not (storage / "repairs").exists()


def test_apply_requires_approval_and_writes_only_the_verified_copy(external):
    project, storage = external
    before = hashes(project)
    analysis, _ = diagnose_run(project, storage)
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        with pytest.raises(ValueError, match="explicit approval"):
            repair.apply(patch["id"])
        repair.review(patch["id"], approve=True)
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        result = repair.apply(patch["id"])
        with pytest.raises(ValueError, match="--trust-project"):
            repair.validate(patch["id"], trust_project=False)
        validation = repair.validate(patch["id"], trust_project=True)
    assert result["application_status"] == "applied"
    applied = result["details"]["application"]
    workspace = Path(applied["workspace_path"])
    assert workspace.is_relative_to(storage) and not workspace.is_relative_to(project)
    assert (workspace / "implementation/fees.py").read_text() == "def rate():\n    return 2\n"
    assert applied["applied_diff_artifact_id"] == patch["artifact_id"]
    assert validation["status"] == "passed" and validation["full_suite_executed"]
    assert validation["comparison"]["conclusive"] and validation["comparison"]["original_failures_resolved"]
    assert validation["targeted"]["status"] == validation["full"]["status"] == "passed"
    assert validation["targeted"]["execution_id"] != validation["full"]["execution_id"]
    assert validation["targeted"]["execution"]["command"] and validation["full"]["execution"]["command"]
    with AnalysisStore(storage) as store:
        report = repair_report(store, analysis, patch_id=patch["id"])
        folder = export_report(store, report, storage.parent / "repair reports")
    assert {file.name for file in folder.iterdir()} == {
        "report.md", "report.json", "diagnosis.json", "validation.json", "proposed-fix.diff",
    }
    assert (folder / "proposed-fix.diff").read_bytes().decode("utf-8") == patch["diff"]
    assert json.loads((folder / "report.json").read_text(encoding="utf-8"))["validation"]["status"] == "passed"
    assert "Suite complète" in (folder / "report.md").read_text(encoding="utf-8")
    write(workspace, "unexpected.txt", "changed applied worktree")
    with AnalysisStore(storage) as store:
        refused = RepairService(store).validate(patch["id"], trust_project=True)
    assert refused["status"] == "not_run" and refused["targeted"]["execution_id"] is None
    assert hashes(project) == before


def test_changed_project_state_makes_an_approved_patch_stale(external):
    project, storage = external
    analysis, _ = diagnose_run(project, storage)
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        repair.review(patch["id"], approve=True)
        write(project, "implementation/fees.py", "def rate():\n    return 9\n")
        changed = hashes(project)
        with pytest.raises(ValueError, match="state changed"):
            repair.apply(patch["id"])
        assert repair.show(patch["id"])["application_status"] == "stale"
    assert not (storage / "repairs" / str(patch["id"]) / "workspace").exists()
    assert hashes(project) == changed


def test_an_edited_diff_cannot_be_applied_after_approval(external):
    project, storage = external
    analysis, _ = diagnose_run(project, storage)
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        repair.review(patch["id"], approve=True)
        artifact = next(item for item in store.get_analysis(analysis)["artifacts"] if item["id"] == patch["artifact_id"])
        (storage / artifact["relative_path"]).write_text("not the approved diff")
        with pytest.raises(ValueError, match="integrity"):
            repair.apply(patch["id"])
        assert store.get_patch(patch["id"])["application_status"] == "failed"
    assert not (storage / "repairs").exists()


def test_full_suite_detects_a_regression_after_the_target_passes(external):
    project, storage = external
    before_source = "def rate(plan):\n    return 1\n"
    write(project, "implementation/fees.py", before_source)
    write(project, "quality checks/test_fees.py", "from fees import rate\n\n"
          "def test_special():\n    assert rate('special') == 2\n\n"
          "def test_regular():\n    assert rate('regular') == 1\n")
    write(project, "README.md", "# Requirements\n\n- `fees.rate('special')` must return `2`.\n")
    before = hashes(project)
    analysis, _ = diagnose_run(project, storage)
    proposal = canonical_diff({"implementation/fees.py": (before_source, "def rate(plan):\n    return 2\n")})
    provider = FakeProvider([{"diff": proposal, "explanation": "Simulated proposal for the documented case."}])
    with AnalysisStore(storage) as store:
        repair = RepairService(store, provider=provider)
        patch = repair.generate(analysis)
        assert len(provider.calls) == 1 and patch["details"]["generation"]["method"] == "provider"
        assert patch["details"]["risk"] == "manual_review"
        repair.review(patch["id"], approve=True)
        repair.apply(patch["id"])
        validation = repair.validate(patch["id"], trust_project=True)
        saved = store.get_analysis(analysis)
        report = repair_report(store, analysis)
    assert validation["targeted"]["status"] == "passed"
    assert validation["status"] == validation["full"]["status"] == "failed"
    assert validation["comparison"]["conclusive"] and validation["comparison"]["original_failures_resolved"]
    regression, = validation["comparison"]["regressions"]
    assert regression.endswith("::test_regular")
    assert saved["validations"][0]["details"]["comparison"] == validation["comparison"]
    assert [run["phase"] for run in saved["test_executions"]] == ["head", "validation", "validation"]
    assert report["validation"]["details"]["comparison"]["regressions"] == [regression]
    markdown = render_markdown(report)
    assert regression in markdown and "Statut `failed`" in markdown
    assert hashes(project) == before


def git(project, *args):
    return subprocess.check_output(
        ["git", "-C", str(project), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "core.autocrlf=false", *args],
        env=git_environment(project), encoding="utf-8", timeout=15,
    ).strip()


def commit(project, subject):
    git(project, "add", "--all")
    git(project, "commit", "-qm", subject)


def test_documented_behavior_change_updates_the_assertion_and_preserves_its_check(external):
    project, storage = external
    git(project, "init", "-q", "-b", "main", "--template=")
    write(project, "implementation/fees.py", "def rate():\n    return 2\n")
    commit(project, "Old requirement and implementation")
    base = run(project, storage)
    assert base["technical_status"] == "tests_passed"
    write(project, "implementation/fees.py", "def rate():\n    return 3\n")
    write(project, "README.md", "# Requirements\n\n- `fees.rate()` must return `3`.\n")
    commit(project, "Documented fee change")
    before = hashes(project)
    analysis, report = diagnose_run(project, storage, base_analysis_id=base["analysis_id"])
    assert report["business_categories"] == {"test_obsolete": 1}
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        assert patch["patch_type"] == "test_patch" and patch["review_status"] == "pending_review"
        assert "-    assert rate() == 2\n+    assert rate() == 3\n" in patch["diff"]
        repair.review(patch["id"], approve=True, note="Documented change checked")
        repair.apply(patch["id"])
        validation = repair.validate(patch["id"], trust_project=True)
    assert validation["status"] == "passed"
    assert hashes(project) == before


def test_validation_child_uses_temporary_profile_without_host_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-private-value")
    monkeypatch.setenv("HOME", str(tmp_path / "host"))
    profile = tmp_path / "stage" / "profile"
    profile.parent.mkdir()
    env = child_environment(Path(sys.executable), profile.parent, workspace=tmp_path, private_profile=True)
    assert env["HOME"] == env["USERPROFILE"] == env["APPDATA"] == str(profile)
    assert "OPENROUTER_API_KEY" not in env and "fixture-private-value" not in env.values()


def test_cli_reopens_every_repair_stage_from_another_process(external, tmp_path):
    project, storage = external
    before = hashes(project)

    def cli(*args, expected=0):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "testrepair.cli", *args, "--storage-dir", str(storage)],
            cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=35,
        )
        assert result.returncode == expected, result.stderr
        return result.stdout or result.stderr

    red = json.loads(cli("run-project", str(project), "--workspace", "copy", "--diagnose",
                         "--python", sys.executable, expected=1))
    analysis = red["analysis_id"]
    generated = json.loads(cli("patch", "generate", analysis))
    patch_id = str(generated["id"])
    assert "pending_review" in cli("patch", "review", patch_id)
    assert "explicit approval" in cli("patch", "apply", patch_id, expected=1)
    assert cli("patch", "export", patch_id) == generated["diff"]
    exported_patch = tmp_path / "exported changes" / "reviewed fix.diff"
    assert json.loads(cli("patch", "export", patch_id, "--output", str(exported_patch)))["patch_id"] == generated["id"]
    assert exported_patch.read_bytes() == generated["diff"].encode("utf-8")
    assert "outside the original project" in cli(
        "patch", "export", patch_id, "--output", str(project / "refuse.diff"), expected=1,
    )
    assert json.loads(cli("patch", "show", patch_id))["review_status"] == "pending_review"
    cli("patch", "approve", patch_id, "--note", "Fixture approval")
    cli("patch", "apply", patch_id)
    assert "--trust-project" in cli("validate", patch_id, expected=1)
    validated = json.loads(cli("validate", patch_id, "--trust-project"))
    assert validated["status"] == "passed" and validated["comparison"]["conclusive"]
    assert json.loads(cli("report", "--analysis-id", analysis))["business_categories"] == {"bug_probable": 1}
    saved = json.loads(cli("report", "--analysis-id", analysis, "--repair", "--patch-id", patch_id))
    assert saved["patch"]["review_status"] == "approved"
    assert saved["patch"]["application_status"] == "applied"
    assert saved["validation"]["id"] == validated["id"]
    assert saved["validation"]["details"]["targeted"]["artifact_ids"]["stdout.txt"]
    positional = json.loads(cli("report", analysis))
    assert positional == saved
    history, = json.loads(cli("history", "--json"))
    assert history["id"] == analysis and history["execution_status"] == "failed"
    assert history["diagnosis_categories"] == ["bug_probable"]
    assert history["patch_status"] == {"id": generated["id"], "review": "approved", "application": "applied"}
    assert history["validation_status"] == "passed"
    markdown = cli("report", analysis, "--format", "markdown")
    assert "Revue `approved` · Application `applied`" in markdown
    assert positional["patch"]["details"]["generation"]["method"] == "literal_ast"
    assert '"method": "literal_ast"' in markdown and '"business_category": "bug_probable"' in markdown
    assert "Test ciblé" in markdown and "Suite complète" in markdown

    stored = json.loads(cli("show", analysis))
    artifacts = {item["id"]: item for item in stored["artifacts"]}
    patch_artifact = artifacts[generated["artifact_id"]]
    log_artifact = artifacts[saved["validation"]["details"]["targeted"]["artifact_ids"]["stdout.txt"]]
    (storage / patch_artifact["relative_path"]).write_bytes(b"changed diff")
    (storage / log_artifact["relative_path"]).unlink()
    damaged = json.loads(cli("report", analysis))
    statuses = {item["id"]: item["status"] for item in damaged["artifacts"]}
    assert statuses[patch_artifact["id"]] == "corrupt" and statuses[log_artifact["id"]] == "missing"
    assert damaged["patch"]["diff"] is None and damaged["diagnosis"] == saved["diagnosis"]
    assert damaged["validation"] == saved["validation"]
    output = tmp_path / "report with unavailable artifacts"
    cli("report", analysis, "--output-dir", str(output))
    assert json.loads((output / "report.json").read_text("utf-8")) == damaged
    assert not (output / "proposed-fix.diff").exists()
    assert "Le diff enregistré est indisponible." in (output / "report.md").read_text("utf-8")
    assert "integrity check failed" in cli("patch", "export", patch_id, expected=1)
    assert hashes(project) == before


def test_selective_pre_patch_run_prevents_a_conclusive_success(external):
    project, storage = external
    write(project, "quality checks/test_another.py", "def test_another():\n    assert 1 + 1 == 2\n")
    analysis, _ = diagnose_run(project, storage, test_path="quality checks/test_fees.py::test_rate")
    with AnalysisStore(storage) as store:
        repair = RepairService(store)
        patch = repair.generate(analysis)
        repair.review(patch["id"], approve=True)
        repair.apply(patch["id"])
        validation = repair.validate(patch["id"], trust_project=True)
    assert validation["targeted"]["status"] == validation["full"]["status"] == "passed"
    assert validation["status"] == "failed" and not validation["comparison"]["conclusive"]
    assert any("test selection" in limitation for limitation in validation["comparison"]["limitations"])


def test_typo_in_repair_storage_does_not_create_a_database(tmp_path, capsys):
    missing = tmp_path / "external project"
    missing.mkdir()
    assert main(["patch", "show", "1", "--storage-dir", str(missing)]) == 1
    assert "No saved analyses" in capsys.readouterr().err
    assert list(missing.iterdir()) == []


@pytest.mark.parametrize("reason", ["uncertain", "environment_error"])
def test_abstention_is_persisted_without_creating_a_patch(external, reason, capsys):
    project, storage = external
    if reason == "uncertain":
        (project / "README.md").unlink()
    else:
        write(project, "quality checks/test_fees.py", "import testrepair_fixture_missing_dependency_71a\n")
    analysis, _ = diagnose_run(project, storage)
    with AnalysisStore(storage) as store:
        outcome = RepairService(store).generate(analysis)
        assert outcome["status"] == "abstained" and outcome["reason_code"] == reason
        assert store.get_analysis(analysis)["patches"] == []
        saved = json.loads(store.read_artifact(analysis, outcome["artifact_id"], max_bytes=5000))
        assert saved["reason_code"] == reason and saved["reason"]
        report = repair_report(store, analysis)
        assert report["patch"] is None and report["validation"]["status"] == "not_run"
        assert report["decisions"][0]["reason_code"] == reason
    assert main(["report", analysis, "--storage-dir", str(storage)]) == 0
    reopened = json.loads(capsys.readouterr().out)
    assert reopened["patch"] is None and reopened["decisions"] == report["decisions"]
    assert reopened["decisions"][0]["reason"]
    if reason == "environment_error":
        assert reopened["diagnosis"]["diagnostic_status"] == "environment_error"
        assert reopened["executions"][0]["status"] == "environment_error"
    else:
        diagnostic, = reopened["diagnosis"]["diagnostics"]
        assert diagnostic["contract"]["missing_information"]
