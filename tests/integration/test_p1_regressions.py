"""Deterministic regression tests for the observed P1 failure modes."""

import json
from pathlib import Path

import pytest

from contracts.models import ModelSettings
from testrepair.ai.fake_provider import FakeProvider
from testrepair.ai.service import analyze_with_provider
from testrepair.pipeline.demo import demo_analyze
from testrepair.pipeline.patch_guard import apply_test_patch
from testrepair.pipeline.runner import run_scenario
from testrepair.pipeline.scenarios import load_scenario
from testrepair.pipeline.workspace import write_files

SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"
P1_SETTINGS = ModelSettings("P1", "simulated")
S04_DIFF = (
    "--- a/tests/case_library.py\n"
    "+++ b/tests/case_library.py\n"
    "@@ -1 +1 @@\n"
    "-from library import Library\n"
    "+from catalog.library import Library\n"
)


def test_p1_s06_repairs_only_the_approved_loan_boundary(tmp_path):
    path = SCENARIOS / "S06"
    scenario = load_scenario(path)
    original, = scenario.test_files
    assert "MAX_ACTIVE_LOANS = 3" in scenario.before_files[0].content
    assert "MAX_ACTIVE_LOANS = 5" in scenario.after_files[0].content
    baseline = (path / original.path).read_bytes()

    result = run_scenario(path, P1_SETTINGS, analyze=demo_analyze, results_root=tmp_path, max_attempts=1)
    assert result.diagnosis == "test_obsolete"
    assert result.technical_status == "tests_passed"
    assert result.before_summary.failed == 2
    assert result.after_summary.passed == 2
    assert result.after_summary.skipped == 0

    run = tmp_path / result.run_id
    before = json.loads((run / "attempt-1/before/pytest.json").read_bytes())
    after = json.loads((run / "attempt-1/after/pytest.json").read_bytes())
    assert len(before["collected"]) == 2
    assert after["collected"] == before["collected"]
    workspace = tmp_path / "patched"
    write_files(workspace, scenario.after_files + scenario.test_files)
    apply_test_patch((run / result.applied_patch_path).read_text("utf-8"), workspace, scenario.allowed_test_files)
    expected = original.content.replace("range(3)", "range(5)").replace('"B003"', '"B005"').replace(
        'assert len(service.active_loans["M001"]) == 3',
        'assert len(service.active_loans["M001"]) == 5',
    )
    assert (workspace / original.path).read_text("utf-8") == expected
    assert (path / original.path).read_bytes() == baseline


@pytest.mark.parametrize(("scenario_id", "diagnosis", "requirement", "after_code", "missing"), [
    ("S08", "bug_probable", "le dernier exemplaire reste empruntable",
     "self.available_copies(book_id) <= 1", []),
    ("S11", "incertain", "la valeur approuvée pour cette version n’est pas renseignée",
     "active_loan_count >= 4", ["Limite approuvée d’emprunts actifs dans la version cible."]),
])
def test_p1_leaves_tests_unchanged_for_bug_or_unknown_contract(
    scenario_id, diagnosis, requirement, after_code, missing, tmp_path,
):
    path = SCENARIOS / scenario_id
    tests = path / "tests/test_library.py"
    baseline = tests.read_bytes()

    result = run_scenario(path, P1_SETTINGS, analyze=demo_analyze, results_root=tmp_path, max_attempts=1)
    assert result.diagnosis == diagnosis
    assert result.technical_status == "no_patch"
    assert result.stage == "analysis"
    assert result.before_summary.failed == 1
    assert result.after_summary is None
    assert result.patch_path is None and result.applied_patch_path is None
    assert tests.read_bytes() == baseline

    attempt = tmp_path / result.run_id / "attempt-1"
    trace = json.loads((attempt / "analysis.json").read_bytes())
    assert requirement in trace["context"]["requirements"]
    assert after_code in trace["context"]["source_files"][0]["content"]
    if scenario_id == "S11":
        assert "-        if active_loan_count >= 3:" in trace["context"]["code_diff"]
    assert trace["analysis"]["proposal"]["patch"] is None
    assert trace["analysis"]["proposal"]["missing_information"] == missing
    assert not list(attempt.glob("*.diff"))
    assert not (attempt / "after").exists()


@pytest.mark.parametrize(("patch", "error"), [
    (S04_DIFF.replace("@@ -1 +1 @@", "@@"), "Expected a numbered unified diff hunk"),
    (S04_DIFF.replace("+from catalog.library", "+from library"), "Expected a change with an old-side anchor"),
    (S04_DIFF + "*** End Patch\n", "Non-unified patch marker"),
], ids=["unnumbered", "no-op", "non-unified-marker"])
def test_p1_rejects_invalid_model_diffs_without_repairing_them(patch, error, tmp_path):
    provider = FakeProvider([{
        "schema_version": "1.0",
        "scenario_id": "S04",
        "diagnosis": "test_obsolete",
        "justification": "The documented import path changed.",
        "missing_information": [],
        "patch": patch,
    }])

    def analyze(context, settings):
        return analyze_with_provider(context, settings, provider)

    result = run_scenario(
        SCENARIOS / "S04", P1_SETTINGS, analyze=analyze, results_root=tmp_path, max_attempts=1,
    )
    assert result.technical_status == "patch_rejected"
    assert result.error == error
    assert result.after_summary is None
    assert result.applied_patch_path is None
    assert (tmp_path / result.run_id / result.patch_path).read_text("utf-8") == patch
