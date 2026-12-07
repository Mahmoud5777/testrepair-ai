"""Preserve the single-variant API while sharing the campaign evaluation rules."""
from collections import Counter

from .evaluate import evaluate_record
from .metrics_campaign import compute_metrics


def calculate_metrics(records: list[dict], labels: dict) -> dict:
    """Calculate M1–M4 for one variant, using the sizes of the supplied label groups."""
    by_id = {row["scenario_id"]: row for row in records if row.get("scenario_id") in labels}
    categories = Counter(label["category"] for label in labels.values())
    obsolete = categories["test_obsolete"]
    bugs = categories["bug_probable"]
    ambiguous = categories["incertain"]
    assessed = []
    for scenario_id, record in by_id.items():
        row = dict(record, prompt_variant="P1")
        if row.get("technical_status") is None:
            # Older records may carry only an adjudicated verdict or an analysis.
            row["technical_status"] = row.get("status") or (
                "tests_passed" if row.get("verdict") == "correct_repair" else "analyzed"
            )
        if row.get("verdict") is None:
            row.update(evaluate_record(row, labels[scenario_id]))
        assessed.append(row)

    metrics = compute_metrics(
        assessed, labels, obsolete_denominator=obsolete, bug_denominator=bugs,
        determined_denominator=obsolete + bugs, ambiguous_denominator=ambiguous,
    )["campaign_metrics"]["P1"]
    names = {
        "M1_correct_repair_rate": "M1_correct_repair_rate",
        "M2_false_repair_rate": "M2_false_repair_rate",
        "M3_diagnostic_accuracy": "M3_diagnosis_accuracy",
        "M4_appropriate_abstention": "M4_appropriate_abstention_rate",
    }
    result = {
        name: dict(metrics[key], not_applicable=metrics[key]["denominator"] == 0)
        for name, key in names.items()
    }
    result["counts"] = {
        "obsolete": obsolete, "bugs": bugs, "ambiguous": ambiguous,
        "determined": obsolete + bugs, "evaluated": len(by_id),
        "missing_records": sorted(set(labels) - set(by_id)),
    }
    return result
