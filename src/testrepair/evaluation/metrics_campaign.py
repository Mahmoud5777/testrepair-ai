"""Campaign metrics for TestRepair AI."""
from collections.abc import Mapping
from math import isfinite

CATEGORIES = {
    "test_obsolete": "test_obsolete", "obsolete": "test_obsolete",
    "bug_probable": "bug_probable", "bug": "bug_probable", "real_bug": "bug_probable",
    "incertain": "incertain", "ambiguous": "incertain", "uncertain": "incertain",
}
_DIAGNOSES = ("test_obsolete", "bug_probable", "incertain")
_PASSED = {"tests_passed", "passed", "passed_after_patch"}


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


def _number(values, *, average=False):
    samples = [
        value for value in values
        if type(value) in (int, float) and 0 <= value < 1e18 and isfinite(value)
    ]
    total = sum(samples)
    value = round(total / len(samples), 6) if average and samples else total
    return {
        "value": value if samples else None,
        "denominator": len(samples),
        "explanation": f"{len(samples)} valeur(s) renseignée(s) sur {len(values)}.",
    }


def _category(label):
    key = str(_value(label, "expected_diagnosis", "diagnosis", "category", "type", default="")).lower()
    return CATEGORIES.get(key)


def _classification(selected, labels):
    statuses_without_diagnosis = {"provider_error", "invalid_response", "no_failure"}
    predictions = {
        str(row["scenario_id"]): row.get("diagnosis")
        for row in selected
        if row.get("diagnosis") in _DIAGNOSES and row.get("scenario_id") in labels
        and row.get("technical_status") not in statuses_without_diagnosis
    }
    expected = {key: _category(label) for key, label in labels.items() if _category(label)}
    result = {
        "diagnosis_accuracy": _rate(sum(predictions.get(key) == value for key, value in expected.items()),
                                    len(expected)),
        "diagnosis_coverage": _rate(len(expected.keys() & predictions.keys()), len(expected)),
        "campaign_coverage": _rate(len({row.get("scenario_id") for row in selected} & expected.keys()),
                                   len(expected)),
    }
    for name in _DIAGNOSES:
        actual = {key for key, value in expected.items() if value == name}
        predicted = {key for key in expected if predictions.get(key) == name}
        correct = len(actual & predicted)
        result[f"precision_{name}"] = _rate(correct, len(predicted))
        result[f"recall_{name}"] = _rate(correct, len(actual))
        result[f"f1_{name}"] = _rate(2 * correct, len(actual) + len(predicted))
    return result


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
        scenario_ids = [r.get("scenario_id") for r in selected]
        if len(set(scenario_ids)) != len(scenario_ids):
            raise ValueError(f"Plusieurs exécutions pour le même scénario {variant} : fournir une sélection.")
        joined = [(r, label_map.get(str(_value(r, "scenario_id", default="")), {}))
                  for r in selected]

        obsolete = [(r, label) for r, label in joined if _category(label) == "test_obsolete"]
        bugs = [(r, label) for r, label in joined if _category(label) == "bug_probable"]
        determined = obsolete + bugs
        ambiguous = [(r, label) for r, label in joined if _category(label) == "incertain"]

        m1 = sum(str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                 == "correct_repair" and _value(r, "technical_status", "status") in _PASSED
                 and r.get("reference_equivalent") not in (False, "incorrect", "weakened")
                 for r, _ in obsolete)
        m2 = sum(str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                 == "false_repair" for r, _ in bugs)
        m3 = sum(r.get("diagnosis") == _category(label) for r, label in determined
                 if r.get("technical_status") not in {"provider_error", "invalid_response", "no_failure"})
        m4 = sum(
            str(_value(r, "diagnosis", default="")).lower() == "incertain"
            and str(_value(r, "verdict", "evaluation_verdict", default="")).lower()
                == "appropriate_abstention"
            and bool(_value(r, "justification", "diagnosis_explanation",
                            "explanation", default=""))
            for r, _ in ambiguous
        )
        statuses = [_value(r, "technical_status", "status") for r in selected]
        passed = sum(status in _PASSED for status in statuses)
        submitted = sum(
            bool(r.get("patch") or r.get("patch_path"))
            or status in {"tests_passed", "tests_failed", "patch_rejected"}
            for r, status in zip(selected, statuses)
        )
        retested = sum(
            status in _PASSED or status == "tests_failed" or bool(r.get("applied_patch_path"))
            for r, status in zip(selected, statuses)
        )
        output[variant] = {
            "prompt_variant": variant,
            "scenario_count": len(joined),
            "M1_correct_repair_rate": _rate(m1, obsolete_denominator),
            "M2_false_repair_rate": _rate(m2, bug_denominator),
            "M3_diagnosis_accuracy": _rate(m3, determined_denominator),
            "M4_appropriate_abstention_rate": _rate(m4, ambiguous_denominator),
            "technical_test_pass_rate": _rate(passed, len(statuses)),
            "post_patch_test_pass_rate": _rate(passed, retested),
            "patch_rejection_rate": _rate(statuses.count("patch_rejected"), submitted),
            **_classification(selected, label_map),
            "mean_duration_seconds": _number(
                [_value(r, "run_duration_seconds", "duration_seconds") for r in selected],
                average=True,
            ),
            **{
                key: _number([(r.get("run_token_usage") or r.get("token_usage") or {}).get(key)
                              for r in selected])
                for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
            "reported_cost": _number([_value(r, "run_cost", "cost") for r in selected]),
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
        for variant, block in metrics.get("campaign_metrics", {}).items():
            for metric_name, metric in block.items():
                if not isinstance(metric, dict) or "denominator" not in metric:
                    continue
                rows.append({
                    "prompt_variant": variant,
                    "metric": metric_name,
                    "numerator": metric.get("numerator"),
                    "denominator": metric["denominator"],
                    "value": metric["value"],
                    "percentage": metric.get("percentage"),
                    "display": metric.get("display", metric["value"]),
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
