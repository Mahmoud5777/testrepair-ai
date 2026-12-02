"""Assign an evaluator verdict independently from the model output."""
from __future__ import annotations

def evaluate_record(record: dict, label: dict) -> dict:
    diagnosis = record.get("diagnosis")
    patch = record.get("patch")
    category = label["category"]
    if record.get("technical_status") not in {"analyzed", "tests_passed", "tests_failed"}:
        verdict = "technical_failure"
    elif category == "test_obsolete":
        if diagnosis == "test_obsolete" and patch and record.get("reference_equivalent") is True:
            verdict = "correct_repair"
        elif diagnosis == "test_obsolete":
            verdict = "incorrect_repair"
        elif diagnosis in {"bug_probable", "incertain"}:
            verdict = "unresolved"
        else:
            verdict = "unresolved"
    elif category == "bug_probable":
        if diagnosis == "bug_probable" and patch is None:
            verdict = "correct_bug_report"
        elif diagnosis == "test_obsolete" or patch is not None:
            verdict = "false_repair"
        else:
            verdict = "missed_bug"
    else:
        if diagnosis == "incertain" and patch is None and record.get("missing_information"):
            verdict = "appropriate_abstention"
        else:
            verdict = "unresolved"
    return {"run_id": record.get("run_id"), "scenario_id": record.get("scenario_id"), "verdict": verdict}
