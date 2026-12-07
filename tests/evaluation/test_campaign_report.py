import csv
import json
from pathlib import Path

import pytest

from testrepair.evaluation.reporting import build_report, export_report, load_labels, load_results


@pytest.fixture
def campaign():
    root = Path(__file__).resolve().parents[2]
    labels = load_labels([root / "evaluation/labels.json"])
    runs = [
        {
            "run_id": f"run-{scenario_id}",
            "scenario_id": scenario_id,
            "prompt_variant": "P1",
            "diagnosis": label["category"],
            "technical_status": "no_patch",
            "patch": None,
        }
        for scenario_id, label in sorted(labels.items())
    ]
    for row in runs[:6]:
        row.update(technical_status="tests_passed", patch_path="attempt-1/proposal.diff")
    runs[10]["missing_information"] = ["Approved per-user loan limit"]
    runs[11].update(
        diagnosis="test_obsolete", technical_status="tests_passed",
        patch_path="attempt-1/proposal.diff",
    )
    return runs, labels


def test_m1_counts_confirmations_without_publishing_an_incomplete_rate(campaign, tmp_path):
    runs, labels = campaign
    pending_report = build_report(runs, labels)
    pending = pending_report["metrics_by_prompt"]["P1"]["M1_correct_repair_rate"]
    assert pending_report["campaign"]["evaluation_verdicts"]["pending_review"] == 6
    assert (pending["numerator"], pending["denominator"], pending["percentage"]) == (0, 6, None)
    assert "0/6 cas évalués, 6 en attente de revue" in pending["explanation"]

    runs[0]["reference_equivalent"] = "correct"
    runs[1]["reference_equivalent"] = "incorrect"
    runs[2]["reference_equivalent"] = "weakened"
    report = build_report(runs, labels)
    assert [row["verdict"] for row in report["verdicts"][:6]] == [
        "correct_repair", "incorrect_repair", "weakened_repair",
        "pending_review", "pending_review", "pending_review",
    ]
    rate = report["metrics_by_prompt"]["P1"]["M1_correct_repair_rate"]
    assert (rate["numerator"], rate["denominator"], rate["value"], rate["status"]) == (
        1, 6, None, "incomplete",
    )
    assert "3/6 cas évalués, 3 en attente de revue et 0 absents" in rate["explanation"]
    _, csv_file, md_file = export_report(report, tmp_path)
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        row = next(row for row in csv.DictReader(stream) if row["metric"] == "M1_correct_repair_rate")
    assert (row["numerator"], row["denominator"], row["percentage"], row["status"]) == (
        "1", "6", "", "incomplete",
    )
    assert "| M1_correct_repair_rate | Non concluante | N/A |" in md_file.read_text(encoding="utf-8")

    for row in runs[3:6]:
        row["reference_equivalent"] = "correct"
    final = build_report(runs, labels)["metrics_by_prompt"]["P1"]["M1_correct_repair_rate"]
    assert (final["numerator"], final["denominator"], final["percentage"]) == (4, 6, 66.67)


def test_missing_scenarios_leave_m1_and_m2_incomplete(campaign):
    runs, labels = campaign
    runs[0]["reference_equivalent"] = True
    metrics = build_report(runs[:1], labels)["metrics_by_prompt"]["P1"]
    m1 = metrics["M1_correct_repair_rate"]
    m2 = metrics["M2_false_repair_rate"]
    m3 = metrics["M3_diagnosis_accuracy"]
    assert (m1["numerator"], m1["denominator"], m1["value"]) == (1, 6, None)
    assert "0 en attente de revue et 5 absents ou sans verdict" in m1["explanation"]
    assert (m2["numerator"], m2["denominator"], m2["value"]) == (0, 4, None)
    assert (m3["numerator"], m3["denominator"], m3["percentage"]) == (1, 10, 10.0)


@pytest.mark.parametrize(
    ("status", "verdict", "false_repairs", "percentage"),
    [("tests_passed", "false_repair", 1, 25.0), ("patch_rejected", "missed_bug", 0, 0.0)],
)
def test_m2_only_penalizes_a_false_repair_that_passed_tests(
    campaign, status, verdict, false_repairs, percentage,
):
    runs, labels = campaign
    runs[6].update(diagnosis="test_obsolete", technical_status=status, patch="proposed patch")
    report = build_report(runs, labels)
    m2 = report["metrics_by_prompt"]["P1"]["M2_false_repair_rate"]
    assert report["verdicts"][6]["verdict"] == verdict
    assert (m2["numerator"], m2["denominator"], m2["percentage"]) == (false_repairs, 4, percentage)


def test_campaign_exports_exact_rates_and_ambiguous_verdicts(campaign, tmp_path):
    runs, labels = campaign
    for row in runs[:6]:
        row["reference_equivalent"] = "correct"
    report = build_report(runs, labels)
    assert report["campaign"]["scenario_ids"] == [f"S{n:02d}" for n in range(1, 13)]
    assert report["campaign"]["evaluation_verdicts"] == {
        "correct_repair": 6, "correct_bug_report": 4, "appropriate_abstention": 1, "unresolved": 1,
    }
    s11, s12 = report["verdicts"][-2:]
    assert s11["missing_information"] == ["Approved per-user loan limit"]
    assert (s12["diagnosis"], s12["expected_diagnosis"], s12["technical_status"]) == (
        "test_obsolete", "incertain", "tests_passed",
    )

    json_file, csv_file, md_file = export_report(report, tmp_path)
    data = json.loads(json_file.read_text(encoding="utf-8"))
    assert data == report
    with csv_file.open(encoding="utf-8-sig", newline="") as stream:
        csv_rates = {row["metric"]: row for row in csv.DictReader(stream)}
    markdown = md_file.read_text(encoding="utf-8")
    expected = {
        "M1_correct_repair_rate": (6, 6, 100.00),
        "M2_false_repair_rate": (0, 4, 0.00),
        "M3_diagnosis_accuracy": (10, 10, 100.00),
        "M4_appropriate_abstention_rate": (1, 2, 50.00),
        "diagnosis_accuracy": (11, 12, 91.67),
        "precision_test_obsolete": (6, 7, 85.71),
        "recall_incertain": (1, 2, 50.00),
        "technical_test_pass_rate": (7, 12, 58.33),
    }
    for key, (numerator, denominator, percentage) in expected.items():
        metric = data["metrics_by_prompt"]["P1"][key]
        assert (metric["numerator"], metric["denominator"], metric["percentage"]) == (
            numerator, denominator, percentage,
        )
        row = csv_rates[key]
        assert (int(row["numerator"]), int(row["denominator"]), float(row["percentage"])) == (
            numerator, denominator, percentage,
        )
        assert f"| {key} | {numerator}/{denominator} ({percentage:.2f}%) | N/A |" in markdown
    assert "| P1 | S12 | test_obsolete | incertain | tests_passed | unresolved |" in markdown


def test_s11_uses_missing_information_from_the_selected_attempt(campaign, tmp_path):
    runs, labels = campaign
    final = {key: value for key, value in runs[10].items() if key != "missing_information"}
    final.update(run_id="s11", attempt=1)
    original = tmp_path / "original" / "s11"
    copy = tmp_path / "selection-copy" / "s11"
    for path in (original, copy):
        path.mkdir(parents=True)
        (path / "result.json").write_text(json.dumps(final), encoding="utf-8")
    attempt = original / "attempt-1"
    attempt.mkdir()
    trace = {"analysis": {"proposal": {"missing_information": runs[10]["missing_information"]}}}
    (attempt / "analysis.json").write_text(json.dumps(trace), encoding="utf-8")

    report = build_report(load_results(copy), labels)
    assert report["verdicts"][0]["verdict"] == "unresolved"
    assert report["metrics_by_prompt"]["P1"]["M4_appropriate_abstention_rate"]["numerator"] == 0
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"runs": ["original/s11/result.json"]}), encoding="utf-8")
    report = build_report(load_results(tmp_path, selection), labels)
    assert report["verdicts"][0]["verdict"] == "appropriate_abstention"
    m4 = report["metrics_by_prompt"]["P1"]["M4_appropriate_abstention_rate"]
    assert (m4["numerator"], m4["denominator"], m4["percentage"]) == (1, 2, 50.0)
