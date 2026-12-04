import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from contracts.models import AnalysisRecord, ModelSettings
from testrepair.pipeline.demo import demo_analyze
from testrepair.pipeline.runner import run_scenario, verify_scenario

SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"
SETTINGS = ModelSettings("P1", "simulated")


@pytest.mark.parametrize(("scenario_id", "diagnosis", "status"), [
    ("S01", "test_obsolete", "tests_passed"),
    ("S02", "test_obsolete", "tests_passed"),
    ("S03", "test_obsolete", "tests_passed"),
    ("S07", "bug_probable", "no_patch"),
    ("S08", "bug_probable", "no_patch"),
    ("S11", "incertain", "no_patch"),
])
def test_assigned_scenario_runs(scenario_id, diagnosis, status, tmp_path):
    scenario = SCENARIOS / scenario_id
    old_tests = (scenario / "tests" / "test_library.py").read_bytes()
    before, target = verify_scenario(scenario, 30)
    assert before.passed
    assert target.summary.failed == 1

    result = run_scenario(scenario, SETTINGS, analyze=demo_analyze, results_root=tmp_path)

    assert result.technical_status == status
    assert result.diagnosis == diagnosis
    assert result.before_summary.failed == 1
    assert result.attempt == 1
    evidence = tmp_path / result.run_id
    analysis = json.loads((evidence / "attempt-1" / "analysis.json").read_text(encoding="utf-8"))
    context = analysis["context"]
    assert set(context) == {
        "schema_version", "run_id", "scenario_id", "requirements", "source_files",
        "test_files", "failures", "code_diff", "attempt",
    }
    assert [file["path"] for file in context["source_files"]] == ["library.py"]
    assert [file["path"] for file in context["test_files"]] == ["tests/test_library.py"]
    assert "before/library.py" in context["code_diff"]
    assert "after/library.py" in context["code_diff"]
    assert (scenario / "tests" / "test_library.py").read_bytes() == old_tests
    if diagnosis == "test_obsolete":
        assert result.after_summary.passed == 2
        assert (evidence / result.patch_path).is_file()
    else:
        assert result.after_summary is None
        assert result.patch_path is None


def test_retry_recreates_original_tests_and_preserves_each_result(tmp_path):
    contexts = []

    def analyzer(context, settings):
        contexts.append(context)
        record = demo_analyze(context, settings)
        if context.attempt == 1:
            return replace(record, proposal=replace(
                record.proposal, patch=record.proposal.patch.replace(".get_book(", ".missing_book("),
            ))
        return record

    result = run_scenario(SCENARIOS / "S01", SETTINGS, analyze=analyzer, results_root=tmp_path)

    assert [context.attempt for context in contexts] == [1, 2]
    assert contexts[0].test_files == contexts[1].test_files
    assert result.attempt == 2
    assert result.technical_status == "tests_passed"
    root = tmp_path / result.run_id
    first = json.loads((root / "attempt-1" / "result.json").read_text(encoding="utf-8"))
    assert first["technical_status"] == "patch_rejected"


def test_invalid_proposal_is_capped_at_two_attempts(tmp_path):
    def analyzer(context, settings):
        return AnalysisRecord(error="bad JSON", error_kind="invalid_response", raw_response="{")

    result = run_scenario(SCENARIOS / "S01", SETTINGS, analyze=analyzer, results_root=tmp_path)

    assert result.attempt == 2
    assert result.technical_status == "invalid_response"
    assert result.after_summary is None


def test_time_limit_before_analysis_is_recorded(tmp_path):
    def unexpected_call(context, settings):
        pytest.fail("Analyzed a run with no usable pytest report")

    result = run_scenario(
        SCENARIOS / "S01", SETTINGS, analyze=unexpected_call, results_root=tmp_path,
        pytest_timeout=0.001,
    )

    assert result.technical_status == "timeout"
    assert result.stage == "pytest_before"
    assert result.attempt == 1


def test_collection_failure_is_visible_in_context(tmp_path):
    scenario = tmp_path / "S01"
    shutil.copytree(SCENARIOS / "S01", scenario)
    (scenario / "tests" / "test_library.py").write_text(
        "from library import MissingName\n", encoding="utf-8",
    )
    contexts = []

    def analyzer(context, settings):
        contexts.append(context)
        return AnalysisRecord(error="recorded", error_kind="invalid_response")

    result = run_scenario(
        scenario, SETTINGS, analyze=analyzer, results_root=tmp_path / "results", max_attempts=1,
    )

    assert result.before_summary.errors == 1
    assert result.before_summary.failed == 0
    assert contexts[0].failures[0].phase == "collection"
    assert "MissingName" in contexts[0].failures[0].message


def test_no_failure_skips_analysis(tmp_path):
    scenario = tmp_path / "S01"
    shutil.copytree(SCENARIOS / "S01", scenario)
    shutil.copyfile(scenario / "before" / "library.py", scenario / "after" / "library.py")

    def unexpected_call(context, settings):
        pytest.fail("Analyzed a passing suite")

    result = run_scenario(
        scenario, SETTINGS, analyze=unexpected_call, results_root=tmp_path / "results",
    )

    assert result.technical_status == "no_failure"
    assert result.before_summary.passed == 2
