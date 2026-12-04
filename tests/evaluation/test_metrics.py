from testrepair.evaluation.metrics import calculate_metrics

def test_metrics_are_zero_safe_and_use_expected_denominators():
    labels = {"S04":{"category":"test_obsolete"},"S09":{"category":"bug_probable"},"S12":{"category":"incertain"}}
    records = [
        {"scenario_id":"S04","diagnosis":"test_obsolete","verdict":"correct_repair"},
        {"scenario_id":"S09","diagnosis":"bug_probable","verdict":"correct_bug_report"},
        {"scenario_id":"S12","diagnosis":"incertain","justification":"Ambiguous","missing_information":["spec"]}
    ]
    result = calculate_metrics(records, labels)
    assert result["M1_correct_repair_rate"]["value"] == 1.0
    assert result["M2_false_repair_rate"]["value"] == 0.0
    assert result["M3_diagnostic_accuracy"]["value"] == 1.0
    assert result["M4_appropriate_abstention"]["value"] == 1.0
