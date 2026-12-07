"""Interpret pipeline outcomes using ground truth and independent reviews."""

VALID_DIAGNOSES = {"analyzed", "tests_passed", "tests_failed", "no_patch", "patch_rejected"}


def _obsolete_verdict(record: dict) -> str:
    if record.get("diagnosis") != "test_obsolete":
        return "unresolved"
    status = record.get("technical_status")
    if not (record.get("patch") or record.get("patch_path")) or status != "tests_passed":
        return "incorrect_repair"
    review = record.get("reference_equivalent")
    if review is None:
        return "pending_review"
    if review == "weakened":
        return "weakened_repair"
    return "correct_repair" if review is True or review == "correct" else "incorrect_repair"


def evaluate_record(record: dict, label: dict) -> dict:
    diagnosis = record.get("diagnosis")
    patch = record.get("patch") or record.get("patch_path")
    category = label["category"]
    status = record.get("technical_status")
    if status == "no_failure":
        verdict = "unresolved"
    elif status not in VALID_DIAGNOSES:
        verdict = "technical_failure"
    elif category == "test_obsolete":
        verdict = _obsolete_verdict(record)
    elif category == "bug_probable":
        if diagnosis == "bug_probable" and patch is None:
            verdict = "correct_bug_report"
        elif patch and status == "tests_passed":
            verdict = "false_repair"
        else:
            verdict = "missed_bug"
    elif category == "incertain":
        if (
            diagnosis == "incertain" and patch is None
            and any(isinstance(item, str) and item.strip()
                    for item in record.get("missing_information") or [])
        ):
            verdict = "appropriate_abstention"
        else:
            verdict = "unresolved"
    else:
        raise ValueError(f"Unknown evaluation category: {category}")
    return {
        "run_id": record.get("run_id"), "scenario_id": record.get("scenario_id"), "verdict": verdict,
    }
