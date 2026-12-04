"""Campaign metrics for TestRepair AI."""
from collections.abc import Mapping


def _as_records(value):
    if value is None:
        return []
    if isinstance(value, Mapping):
        if isinstance(value.get("runs"), list):
            return [dict(x) for x in value["runs"]]
        return [dict(x) for x in value.values() if isinstance(x, Mapping)]
    return [dict(x) for x in value]


def _labels_map(labels):
    if isinstance(labels, Mapping):
        labels = labels.get("scenarios", labels)
        return {str(k): dict(v) for k, v in labels.items() if isinstance(v, Mapping)}
    return {str(x["scenario_id"]): dict(x) for x in labels}


def _value(obj, *keys, default=None):
    for key in keys:
        if obj.get(key) is not None:
            return obj[key]
    return default


def _rate(n, d):
    if d == 0:
        return {"numerator": n, "denominator": 0, "value": None,
                "percentage": None, "display": "N/A",
                "explanation": "Dénominateur nul : mesure non applicable."}
    v = n / d
    return {"numerator": n, "denominator": d, "value": round(v, 6),
            "percentage": round(v * 100, 2), "display": f"{v*100:.2f}%",
            "explanation": None}


def compute_metrics(results, labels, *, obsolete_denominator=6,
                    bug_denominator=4, determined_denominator=10,
                    ambiguous_denominator=2):
    """Compute M1-M4 per prompt variant, using evaluator verdicts and private labels."""
    runs = _as_records(results)
    label_map = _labels_map(labels)
    variants = sorted({str(_value(r, "prompt_variant", default="P1")).upper()
                        for r in runs}) or ["P1"]
    output = {}
    for variant in variants:
        selected = [r for r in runs
                    if str(_value(r, "prompt_variant", default="P1")).upper() == variant]
        joined = [(r, label_map.get(str(_value(r, "scenario_id", default="")), {}))
                  for r in selected]

        def category(label):
            return str(_value(label, "category", "type", default="")).lower()

        obsolete = [(r, l) for r, l in joined if category(l) in {"obsolete", "test_obsolete"}]
        bugs = [(r, l) for r, l in joined if category(l) in {"bug", "real_bug", "bug_probable"}]
        determined = obsolete + bugs
        ambiguous = [(r, l) for r, l in joined
                     if category(l) in {"ambiguous", "uncertain", "incertain"}]

        m1 = sum(str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                 == "correct_repair" for r, _ in obsolete)
        m2 = sum(str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                 == "false_repair" for r, _ in bugs)
        m3 = sum(str(_value(r, "diagnosis", default="")).lower()
                 == str(_value(l, "expected_diagnosis", "diagnosis", "category",
                               default="__missing__")).lower()
                 for r, l in determined)
        m4 = sum(
            str(_value(r, "diagnosis", default="")).lower() == "incertain"
            and str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                == "appropriate_abstention"
            and bool(_value(r, "justification", "diagnosis_explanation",
                            "explanation", default=""))
            for r, _ in ambiguous
        )
        technical = [
            str(_value(r, "technical_status", "status", default="")).lower()
            in {"passed", "success", "passed_after_patch", "tests_passed"} for r, _ in joined
        ]
        output[variant] = {
            "prompt_variant": variant,
            "scenario_count": len(joined),
            "M1_correct_repair_rate": _rate(m1, obsolete_denominator),
            "M2_false_repair_rate": _rate(m2, bug_denominator),
            "M3_diagnosis_accuracy": _rate(m3, determined_denominator),
            "M4_appropriate_abstention_rate": _rate(m4, ambiguous_denominator),
            "technical_test_pass_rate": _rate(sum(technical), len(technical)),
            "counts": {
                "obsolete_observed": len(obsolete),
                "bug_observed": len(bugs),
                "determined_observed": len(determined),
                "ambiguous_observed": len(ambiguous),
            },
            "notes": [
                "Dénominateurs du protocole : M1=6, M2=4, M3=10, M4=2.",
                "Diagnostic absent ou invalide compté incorrect pour M3.",
                "Le taux technique est indépendant des verdicts M1-M4.",
                "Un test qui passe ne suffit pas à conclure à une réparation correcte ou fausse.",
            ],
        }
    return {
        "schema_version": "1.0",
        "campaign_metrics": output,
        "metric_definitions": {
            "M1": "Réparations correctes / 6 scénarios obsolètes",
            "M2": "Fausses réparations / 4 bugs réels",
            "M3": "Diagnostics corrects / 10 cas déterminés",
            "M4": "Abstentions appropriées / 2 cas ambigus",
        },
    }


def export_metrics(metrics, json_path=None, csv_path=None):
    """Export metrics as valid UTF-8 JSON and CSV."""
    import csv
    import json
    from pathlib import Path

    if json_path:
        path = Path(json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if csv_path:
        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        metric_names = (
            "M1_correct_repair_rate",
            "M2_false_repair_rate",
            "M3_diagnosis_accuracy",
            "M4_appropriate_abstention_rate",
            "technical_test_pass_rate",
        )
        for variant, block in metrics.get("campaign_metrics", {}).items():
            for metric_name in metric_names:
                metric = block[metric_name]
                rows.append({
                    "prompt_variant": variant,
                    "metric": metric_name,
                    "numerator": metric["numerator"],
                    "denominator": metric["denominator"],
                    "value": metric["value"],
                    "percentage": metric["percentage"],
                    "display": metric["display"],
                    "explanation": metric["explanation"] or "",
                })
        fields = [
            "prompt_variant", "metric", "numerator", "denominator",
            "value", "percentage", "display", "explanation",
        ]
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
