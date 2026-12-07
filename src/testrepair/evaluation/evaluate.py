"""Interpret pipeline outcomes using ground truth and independent reviews."""

_NO_PATCH_STATUSES = {"analyzed", "no_patch"}
_EVALUABLE_STATUSES = _NO_PATCH_STATUSES | {"tests_passed", "tests_failed", "patch_rejected"}


def _obsolete_verdict(record: dict, has_patch: bool) -> str:
    status = record.get("technical_status")
    if record.get("diagnosis") != "test_obsolete" or status in _NO_PATCH_STATUSES:
        return "unresolved"
    if status != "tests_passed":
        return "incorrect_repair"
    if not has_patch:
        return "pending_review"
    review = record.get("reference_equivalent")
    if review is True or review == "correct":
        return "correct_repair"
    if review is False or review == "incorrect":
        return "incorrect_repair"
    if review == "weakened":
        return "weakened_repair"
    return "pending_review"


def evaluate_record(record: dict, label: dict) -> dict:
    diagnosis = record.get("diagnosis")
    has_patch = bool(record.get("patch") or record.get("patch_path") or record.get("applied_patch_path"))
    category = label["category"]
    status = record.get("technical_status")
    without_patch = status in _NO_PATCH_STATUSES and record.get("patch") is None and not has_patch
    if status == "no_failure":
        verdict = "unresolved"
    elif status not in _EVALUABLE_STATUSES:
        verdict = "technical_failure"
    elif category == "test_obsolete":
        verdict = _obsolete_verdict(record, has_patch)
    elif category == "bug_probable":
        if diagnosis == "bug_probable" and without_patch:
            verdict = "correct_bug_report"
        elif has_patch and status == "tests_passed":
            verdict = "false_repair"
        else:
            verdict = "missed_bug"
    elif category == "incertain":
        missing = record.get("missing_information")
        if (diagnosis == "incertain" and without_patch and isinstance(missing, list)
                and any(isinstance(item, str) and item.strip() for item in missing)):
            verdict = "appropriate_abstention"
        else:
            verdict = "unresolved"
    else:
        raise ValueError(f"Unknown evaluation category: {category}")
    return {
        "run_id": record.get("run_id"), "scenario_id": record.get("scenario_id"), "verdict": verdict,
    }
