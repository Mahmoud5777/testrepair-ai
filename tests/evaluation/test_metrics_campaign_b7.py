import json
from src.testrepair.evaluation.metrics_campaign import compute_metrics, export_metrics

LABELS = {
    **{f"S{i:02d}": {"category":"obsolete","expected_diagnosis":"test_obsolete"}
       for i in (4,5,6,7,8,11)},
    **{f"S{i:02d}": {"category":"bug","expected_diagnosis":"bug_probable"}
       for i in (1,2,9,10)},
    **{f"S{i:02d}": {"category":"ambiguous","expected_diagnosis":"incertain"}
       for i in (3,12)}
}

def campaign(variant="P1"):
    out=[]
    for sid,label in LABELS.items():
        cat=label["category"]
        out.append({"scenario_id":sid,"prompt_variant":variant,
                    "diagnosis":label["expected_diagnosis"],
                    "verdict":{"obsolete":"correct_repair","bug":"correct_bug_report",
                               "ambiguous":"appropriate_abstention"}[cat],
                    "technical_status":"passed",
                    "justification":"Evidence and uncertainty are explained."})
    return out

def test_protocol_denominators_and_perfect_campaign():
    m=compute_metrics(campaign(),LABELS)["campaign_metrics"]["P1"]
    assert m["M1_correct_repair_rate"]["denominator"] == 6
    assert m["M1_correct_repair_rate"]["percentage"] == 100
    assert m["M2_false_repair_rate"]["denominator"] == 4
    assert m["M3_diagnosis_accuracy"]["denominator"] == 10
    assert m["M4_appropriate_abstention_rate"]["percentage"] == 100

def test_missing_diagnosis_counts_wrong():
    runs=campaign(); runs[0]["diagnosis"]=None
    m=compute_metrics(runs,LABELS)["campaign_metrics"]["P1"]
    assert m["M3_diagnosis_accuracy"]["numerator"] == 9

def test_technical_pass_does_not_make_repair_correct():
    runs=campaign(); runs[0]["verdict"]="incorrect_repair"
    m=compute_metrics(runs,LABELS)["campaign_metrics"]["P1"]
    assert m["technical_test_pass_rate"]["percentage"] == 100
    assert m["M1_correct_repair_rate"]["numerator"] == 5

def test_false_repair_requires_evaluator_verdict():
    runs=campaign()
    next(x for x in runs if x["scenario_id"]=="S09")["verdict"]="false_repair"
    m=compute_metrics(runs,LABELS)["campaign_metrics"]["P1"]
    assert m["M2_false_repair_rate"]["numerator"] == 1
    assert m["M2_false_repair_rate"]["percentage"] == 25

def test_zero_denominator_is_na():
    m=compute_metrics([],{},obsolete_denominator=0)["campaign_metrics"]["P1"]
    assert m["M1_correct_repair_rate"]["value"] is None
    assert m["M1_correct_repair_rate"]["display"] == "N/A"

def test_prompt_variants_are_separate():
    m=compute_metrics(campaign("P1")+campaign("P2"),LABELS)["campaign_metrics"]
    assert set(m)=={"P1","P2"}

def test_json_and_csv_export(tmp_path):
    m=compute_metrics(campaign(),LABELS)
    jp=tmp_path/"reports"/"metrics.json"; cp=tmp_path/"reports"/"metrics.csv"
    export_metrics(m,jp,cp)
    assert json.loads(jp.read_text(encoding="utf-8"))["schema_version"]=="1.0"
    assert "M1_correct_repair_rate" in cp.read_text(encoding="utf-8-sig")
