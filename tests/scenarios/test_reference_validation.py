"""Check independent references and the offline pipeline against versioned labels."""

import json
from pathlib import Path

import pytest

from contracts.models import FileContent, ModelSettings
from testrepair.pipeline.demo import demo_analyze
from testrepair.pipeline.pytest_runner import run_pytest
from testrepair.pipeline.runner import run_scenario
from testrepair.pipeline.scenarios import load_scenario
from testrepair.pipeline.workspace import write_files

ROOT = Path(__file__).resolve().parents[2]
LABELS = json.loads((ROOT / "evaluation/labels.json").read_text(encoding="utf-8"))
CASES = sorted(LABELS)
HANDOFF_CASES = {"S01", "S02", "S03", "S07", "S08"}


@pytest.mark.parametrize("scenario_id", CASES)
def test_reference_and_expected_outcome(scenario_id, tmp_path):
    path = ROOT / "scenarios" / scenario_id
    scenario = load_scenario(path)
    label = LABELS[scenario_id]
    diagnosis = label["expected_diagnosis"]
    test_name = f"test_{scenario_id.lower()}.py"
    reference_folder = (
        ROOT / "handoff/partie-a/reference_tests" if scenario_id in HANDOFF_CASES
        else ROOT / "evaluation/reference_tests"
    )

    result = run_scenario(
        path, ModelSettings("P1", "simulated"), analyze=demo_analyze,
        results_root=tmp_path / "runs", max_attempts=1,
    )
    assert result.diagnosis == diagnosis
    run = tmp_path / "runs" / result.run_id
    analysis = json.loads((run / "attempt-1/analysis.json").read_text(encoding="utf-8"))["analysis"]
    if diagnosis == "incertain":
        assert label["missing_information"]
        assert analysis["proposal"]["missing_information"]
        assert result.technical_status == "no_patch"
        assert result.patch_path is None and result.applied_patch_path is None
        return

    reference = (reference_folder / test_name).read_text(encoding="utf-8")
    check = (FileContent("tests/test_reference.py", reference),)
    target = tmp_path / "target"
    write_files(target, scenario.after_files + check)
    after = run_pytest(target, tmp_path / "reference-target", 30)
    assert not after.error, after.error
    if diagnosis == "test_obsolete":
        assert after.passed
        assert result.technical_status == "tests_passed"
        assert result.patch_path and result.applied_patch_path
        assert (run / result.applied_patch_path).read_text(encoding="utf-8")
    else:
        initial = tmp_path / "initial"
        write_files(initial, scenario.before_files + check)
        assert run_pytest(initial, tmp_path / "reference-initial", 30).passed
        assert after.summary.failed == 1 and after.summary.errors == 0
        assert result.technical_status == "no_patch"
        assert result.patch_path is None and result.applied_patch_path is None
