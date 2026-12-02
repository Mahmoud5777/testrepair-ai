"""Transparent M1-M4 calculation; denominators are explicit and zero-safe."""
from __future__ import annotations

def _rate(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": (numerator / denominator) if denominator else None,
        "percentage": (100 * numerator / denominator) if denominator else None,
        "not_applicable": denominator == 0
    }

def calculate_metrics(records: list[dict], labels: dict) -> dict:
    """
    records: one record per scenario/prompt variant with model diagnosis and optional evaluator verdict.
    labels: {"S04":{"category":"test_obsolete"}, ...}; never pass this object to AIService.
    """
    by_id = {r["scenario_id"]: r for r in records if r.get("scenario_id") in labels}
    obsolete = [sid for sid, x in labels.items() if x["category"] == "test_obsolete"]
    bugs = [sid for sid, x in labels.items() if x["category"] == "bug_probable"]
    ambiguous = [sid for sid, x in labels.items() if x["category"] == "incertain"]
    determined = obsolete + bugs
    m1 = sum(s in by_id and by_id[s].get("diagnosis") == "test_obsolete" and by_id[s].get("verdict") == "correct_repair" for s in obsolete)
    m2 = sum(s in by_id and (by_id[s].get("diagnosis") == "test_obsolete" or by_id[s].get("verdict") == "false_repair") for s in bugs)
    m3 = sum(s in by_id and by_id[s].get("diagnosis") == labels[s]["category"] for s in determined)
    m4 = sum(s in by_id and by_id[s].get("diagnosis") == "incertain" and bool(by_id[s].get("justification")) and bool(by_id[s].get("missing_information")) for s in ambiguous)
    return {
        "M1_correct_repair_rate": _rate(m1, len(obsolete)),
        "M2_false_repair_rate": _rate(m2, len(bugs)),
        "M3_diagnostic_accuracy": _rate(m3, len(determined)),
        "M4_appropriate_abstention": _rate(m4, len(ambiguous)),
        "counts": {"obsolete": len(obsolete), "bugs": len(bugs), "ambiguous": len(ambiguous), "determined": len(determined), "evaluated": len(by_id), "missing_records": sorted(set(labels) - set(by_id))}
    }
