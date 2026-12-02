"""Build reproducible P1/P2 evaluation reports from saved campaign results.

This module deliberately performs no model calls. Ground-truth labels are loaded
only by the evaluator, never by the AI prompt builder or provider.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def _read_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as stream:
        return json.load(stream)


def load_results(path: str | Path) -> list[dict[str, Any]]:
    """Load a JSON array, {results: [...]}, or JSONL campaign export."""
    raw = Path(path).read_text(encoding="utf-8").strip()
    if not raw:
        return []
    try:
        value = json.loads(raw)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            rows = value.get("results", value.get("runs", []))
            if not isinstance(rows, list):
                raise ValueError("Le champ 'results'/'runs' doit être une liste.")
            return rows
    except json.JSONDecodeError:
        pass
    rows = []
    for number, line in enumerate(raw.splitlines(), 1):
        if line.strip():
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL invalide ligne {number}: {exc}") from exc
            if not isinstance(item, dict):
                raise ValueError(f"La ligne {number} doit contenir un objet JSON.")
            rows.append(item)
    return rows


def load_labels(paths: Iterable[str | Path]) -> dict[str, Any]:
    """Merge label files without modifying the source files."""
    merged: dict[str, Any] = {}
    for path in paths:
        if not path:
            continue
        data = _read_json(path)
        if isinstance(data, dict) and "labels" in data and isinstance(data["labels"], dict):
            data = data["labels"]
        if not isinstance(data, dict):
            raise ValueError(f"Le fichier de labels {path} doit contenir un objet JSON.")
        overlap = set(merged).intersection(data)
        if overlap:
            raise ValueError(f"Labels dupliqués entre fichiers: {', '.join(sorted(overlap))}")
        merged.update(data)
    return merged


def _normalise_variant(row: dict[str, Any]) -> str:
    value = row.get("prompt_variant") or row.get("prompt") or row.get("variant") or "unknown"
    return str(value).upper()


def _metric_value(metrics: dict[str, Any], key: str) -> str:
    item = metrics.get(key)
    if isinstance(item, dict):
        value = item.get("percentage", item.get("value", item.get("rate")))
        if value is None:
            return str(item.get("status", "N/A"))
        unit = "%" if item.get("percentage") is not None else ""
        return f"{value}{unit}"
    return "N/A" if item is None else str(item)


def _flatten_metrics(metrics: dict[str, Any], variant: str) -> list[dict[str, Any]]:
    rows = []
    for key, value in metrics.items():
        if isinstance(value, dict):
            rows.append({
                "prompt_variant": variant,
                "metric": key,
                "value": value.get("value", value.get("percentage")),
                "percentage": value.get("percentage"),
                "numerator": value.get("numerator"),
                "denominator": value.get("denominator"),
                "status": value.get("status", ""),
                "explanation": value.get("explanation", ""),
            })
        else:
            rows.append({
                "prompt_variant": variant, "metric": key, "value": value,
                "percentage": "", "numerator": "", "denominator": "",
                "status": "", "explanation": "",
            })
    return rows


def build_report(results: list[dict[str, Any]], labels: dict[str, Any]) -> dict[str, Any]:
    """Evaluate P1 and P2 separately and prepare transparent run diagnostics."""
    try:
        from src.testrepair.evaluation.metrics_campaign import compute_metrics
    except ImportError:
        from .metrics_b7 import compute_metrics

    variants = {}
    for variant in ("P1", "P2"):
        subset = [row for row in results if _normalise_variant(row) == variant]
        variants[variant] = compute_metrics(subset, labels)

    counts = Counter(_normalise_variant(row) for row in results)
    diagnoses = Counter(str(row.get("diagnosis", "missing")) for row in results)
    statuses = Counter(str(row.get("technical_status", "missing")) for row in results)
    verdicts = Counter(str(row.get("verdict", row.get("evaluation_verdict", "not_evaluated")))
                       for row in results)
    attempts = Counter(str(row.get("attempt", "unknown")) for row in results)

    return {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "campaign": {
            "total_runs": len(results),
            "runs_by_prompt": dict(counts),
            "diagnoses": dict(diagnoses),
            "technical_statuses": dict(statuses),
            "evaluation_verdicts": dict(verdicts),
            "attempts": dict(attempts),
            "scenario_ids": sorted({str(r.get("scenario_id", "unknown")) for r in results}),
        },
        "metrics_by_prompt": variants,
        "methodology": {
            "P1": "Prompt de base : diagnostic et proposition JSON.",
            "P2": "Prompt renforcé : distinction évolution/bug, conservation des assertions et abstention.",
            "ground_truth_is_separate": True,
            "technical_pass_rate_is_not_repair_quality": True,
            "expected_campaign_size": {"scenarios": 12, "executions": 24, "max_model_calls": 48},
        },
    }


def export_report(report: dict[str, Any], output_dir: str | Path) -> tuple[Path, Path, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    json_path = output / "campaign_report.json"
    csv_path = output / "campaign_metrics.csv"
    md_path = output / "campaign_report.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    rows = []
    for variant, metrics in report.get("metrics_by_prompt", {}).items():
        rows.extend(_flatten_metrics(metrics, variant))
    fields = ["prompt_variant", "metric", "value", "percentage", "numerator",
              "denominator", "status", "explanation"]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# Rapport de campagne TestRepair AI", "",
        f"- Généré le (UTC) : {report.get('generated_at_utc', 'N/A')}",
        f"- Exécutions analysées : {report.get('campaign', {}).get('total_runs', 0)}",
        f"- Répartition : `{json.dumps(report.get('campaign', {}).get('runs_by_prompt', {}), ensure_ascii=False)}`",
        "", "## Comparaison des prompts", "",
        "| Indicateur | P1 | P2 |", "|---|---:|---:|",
    ]
    metric_keys = []
    for variant in ("P1", "P2"):
        for key in report.get("metrics_by_prompt", {}).get(variant, {}):
            if key not in metric_keys:
                metric_keys.append(key)
    for key in metric_keys:
        p1 = _metric_value(report.get("metrics_by_prompt", {}).get("P1", {}), key)
        p2 = _metric_value(report.get("metrics_by_prompt", {}).get("P2", {}), key)
        lines.append(f"| {key} | {p1} | {p2} |")
    lines += [
        "", "## Contrôles de traçabilité", "",
        f"- Scénarios présents : {', '.join(report.get('campaign', {}).get('scenario_ids', [])) or 'aucun'}",
        f"- Diagnostics : `{json.dumps(report.get('campaign', {}).get('diagnoses', {}), ensure_ascii=False)}`",
        f"- Statuts techniques : `{json.dumps(report.get('campaign', {}).get('technical_statuses', {}), ensure_ascii=False)}`",
        f"- Verdicts : `{json.dumps(report.get('campaign', {}).get('evaluation_verdicts', {}), ensure_ascii=False)}`",
        "", "## Interprétation", "",
        "Le taux de réussite technique des tests ne prouve pas à lui seul qu'une réparation est correcte. "
        "Les métriques M1 à M4 évaluent séparément la qualité du diagnostic et de la réparation. "
        "Une métrique sans dénominateur exploitable doit rester `N/A`, et non être assimilée à zéro.",
        "",
        "Les résultats de ce rapport proviennent exclusivement des exécutions sauvegardées. "
        "Aucun appel au modèle n'est effectué pendant la génération du rapport.",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, csv_path, md_path
