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
