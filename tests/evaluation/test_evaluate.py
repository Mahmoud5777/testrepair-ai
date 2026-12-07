import pytest

from testrepair.evaluation.evaluate import evaluate_record

def test_bug_report_verdict():
    result = evaluate_record({"scenario_id":"S09","run_id":"r","diagnosis":"bug_probable",
                              "patch":None,"technical_status":"analyzed"},
                             {"category":"bug_probable"})
    assert result["verdict"] == "correct_bug_report"

def test_ambiguous_abstention_verdict():
    result = evaluate_record({"scenario_id":"S12","run_id":"r","diagnosis":"incertain",
                              "patch":None,"missing_information":["clarify"],"technical_status":"analyzed"},
                             {"category":"incertain"})
    assert result["verdict"] == "appropriate_abstention"


@pytest.mark.parametrize("changes", [
    {"missing_information": None},
    {"missing_information": []},
    {"missing_information": ["  "]},
    {"missing_information": "Approved limit"},
    {"patch": ""},
    {"patch_path": "attempt-1/proposal.diff"},
    {"applied_patch_path": "attempt-1/applied.diff"},
    {"technical_status": "tests_passed"},
])
def test_ambiguous_verdict_requires_explicit_missing_information_and_no_patch(changes):
    record = {
        "scenario_id": "S11", "diagnosis": "incertain", "technical_status": "no_patch",
        "missing_information": ["Approved limit"], "patch": None,
        **changes,
    }
    assert evaluate_record(record, {"category": "incertain"})["verdict"] == "unresolved"
