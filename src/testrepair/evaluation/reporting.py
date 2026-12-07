"""Build reproducible P1/P2 evaluation reports from saved campaign results.

This module deliberately performs no model calls. Ground-truth labels are loaded
only by the evaluator, never by the AI prompt builder or provider.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from testrepair.evaluation.evaluate import evaluate_record
from testrepair.evaluation.metrics_campaign import _number, compute_metrics


def _read_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as stream:
        return json.load(stream)


def _load_run(path: Path, record: dict[str, Any]) -> dict[str, Any]:
    attempt = record.get("attempt")
    if attempt in (1, 2):
        attempts = []
        for number in range(1, attempt + 1):
            attempt_path = path.parent / f"attempt-{number}" / "result.json"
            if attempt_path.is_file():
                attempts.append(_read_json(attempt_path))
            elif number == attempt:
                attempts.append(record)
        durations = [row.get("duration_seconds") for row in attempts]
        record["run_duration_seconds"] = _number(durations)["value"]
        tokens = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = _number([(row.get("token_usage") or {}).get(key) for row in attempts])["value"]
            if value is not None:
                tokens[key] = value
        record["run_token_usage"] = tokens or None
        record["run_cost"] = _number([row.get("cost") for row in attempts])["value"]
        trace_path = path.parent / f"attempt-{attempt}" / "analysis.json"
        if trace_path.is_file():
            trace = _read_json(trace_path)
            proposal = (trace.get("analysis") or {}).get("proposal")
            if isinstance(proposal, dict):
                for field in ("patch", "justification", "missing_information"):
                    if field in proposal:
                        record[field] = proposal[field]
    return record


def _selected_paths(root: Path, selection: Path) -> list[Path]:
    data = _read_json(selection)
    entries = data.get("runs") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries or not all(isinstance(item, str) for item in entries):
        raise ValueError("La sélection doit contenir une liste non vide de chemins result.json.")
    root = root.resolve()
    paths = []
    for entry in entries:
        rel = PurePosixPath(entry)
        path = (root / rel).resolve()
        if (
            rel.is_absolute() or "\\" in entry or ":" in entry or ".." in rel.parts
            or rel.name != "result.json" or not path.is_relative_to(root) or not path.is_file()
        ):
            raise ValueError(f"Résultat sélectionné introuvable ou hors de la campagne : {entry}")
        paths.append(path)
    if len(set(paths)) != len(paths):
        raise ValueError("Un même résultat apparaît plusieurs fois dans la sélection.")
    return paths


def load_results(path: str | Path, selection: Path | None = None) -> list[dict[str, Any]]:
    """Read final run evidence, an explicit campaign selection, JSON or JSONL."""
    path = Path(path)
    if path.is_dir():
        if selection is None and (path / "campaign-selection.json").is_file():
            selection = path / "campaign-selection.json"
        if selection is not None:
            candidates = _selected_paths(path, selection)
        elif (path / "result.json").is_file():
            candidates = [path / "result.json"]
        else:
            candidates = sorted(path.rglob("result.json"))
        runs = {}
        for candidate in candidates:
            record = _read_json(candidate)
            # Ignore the result copies saved inside individual attempt directories.
            if isinstance(record, dict) and candidate.parent.name == record.get("run_id"):
                row = _load_run(candidate, record)
                run_id = row["run_id"]
                if run_id in runs and runs[run_id] != row:
                    raise ValueError(f"Copies incohérentes de l’exécution {run_id}")
                runs[run_id] = row
            elif selection is not None:
                raise ValueError(f"Ce fichier ne correspond pas à un résultat final : {candidate}")
        if not runs:
            raise ValueError(f"Aucun résultat de scénario sous {path}")
        return list(runs.values())
    if selection is not None:
        raise ValueError("--selection requiert un dossier en entrée.")
    if path.name == "result.json":
        record = _read_json(path)
        if isinstance(record, dict) and path.parent.name == record.get("run_id"):
            return [_load_run(path, record)]
    raw = path.read_text(encoding="utf-8-sig").strip()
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
    item = metrics.get(key, {})
    if item.get("percentage") is not None:
        return f"{item['numerator']}/{item['denominator']} ({item['percentage']:.2f}%)"
    if item.get("value") is None:
        return str(item.get("display", "N/A"))
    return str(item["value"])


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
    """Join final pipeline runs to labels, reviews and metrics."""
    evaluated = []
    for source in results:
        row = dict(source)
        row["prompt_variant"] = _normalise_variant(row)
        scenario = row.get("scenario_id")
        label = labels.get(scenario)
        if label is None:
            raise ValueError(f"Label manquant pour le scénario {scenario}")
        if row["prompt_variant"] not in {"P1", "P2"}:
            raise ValueError(f"Variante inconnue pour le scénario {scenario}")
        row["expected_diagnosis"] = label.get("expected_diagnosis", label["category"])
        row.update(evaluate_record(row, label))
        evaluated.append(row)
    results = evaluated

    variants = {}
    for variant in ("P1", "P2"):
        subset = [row for row in results if _normalise_variant(row) == variant]
        if subset:
            campaign = compute_metrics(subset, labels)["campaign_metrics"]
            variants[variant] = {
                key: value for key, value in campaign[variant].items()
                if isinstance(value, dict) and "denominator" in value
            }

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
        "verdicts": [
            {"run_id": row.get("run_id"), "scenario_id": row.get("scenario_id"),
             "prompt_variant": row.get("prompt_variant"),
             "diagnosis": row.get("diagnosis"),
             "expected_diagnosis": row["expected_diagnosis"],
             "technical_status": row.get("technical_status"),
             "missing_information": row.get("missing_information"),
             "attempt": row.get("attempt"),
             "verdict": row.get("verdict", row.get("evaluation_verdict", "not_evaluated"))}
            for row in results
        ],
        "methodology": {
            "P1": "Prompt de base : diagnostic et proposition JSON.",
            "P2": "Prompt renforcé : distinction évolution/bug, conservation des assertions et abstention.",
            "ground_truth_is_separate": True,
            "technical_pass_rate_is_not_repair_quality": True,
            "expected_campaign_size": {"scenarios": len(labels), "executions": 2 * len(labels)},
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

    campaign = report["campaign"]
    variants = report["metrics_by_prompt"]
    lines = [
        "# Rapport de campagne TestRepair AI", "",
        f"- Généré le (UTC) : {report.get('generated_at_utc', 'N/A')}",
        f"- {campaign['total_runs']} exécutions analysées pour {len(campaign['scenario_ids'])} scénarios",
        f"- Exécutions par variante : `{json.dumps(campaign['runs_by_prompt'], ensure_ascii=False)}`",
        "", "## Mesures par variante", "",
    ]
    if "P2" not in variants:
        lines.extend(["Cette sélection ne contient aucune exécution P2.", ""])
    lines.extend(["| Indicateur | P1 | P2 |", "|---|---:|---:|"])
    metric_keys = dict.fromkeys(key for metrics in variants.values() for key in metrics)
    for key in metric_keys:
        p1 = _metric_value(variants.get("P1", {}), key)
        p2 = _metric_value(variants.get("P2", {}), key)
        lines.append(f"| {key} | {p1} | {p2} |")
    lines.extend(["", "## Dénominateurs du protocole", ""])
    for variant, metrics in variants.items():
        for key, metric in metrics.items():
            if key.startswith(("M1_", "M2_", "M3_", "M4_")):
                lines.append(f"- {variant} · {key[:2]}. {metric['explanation']}")
    lines += [
        "", "## Résultats par scénario", "",
        "| Variante | Scénario | Diagnostic | Attendu | Statut technique | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for row in sorted(report["verdicts"], key=lambda row: (row["prompt_variant"], row["scenario_id"])):
        diagnosis = row["diagnosis"] or "—"
        lines.append(
            f'| {row["prompt_variant"]} | {row["scenario_id"]} | {diagnosis} | {row["expected_diagnosis"]} | '
            f'{row["technical_status"]} | {row["verdict"]} |'
        )
    lines += [
        "", "## Contrôles de traçabilité", "",
        f"- Scénarios présents : {', '.join(report.get('campaign', {}).get('scenario_ids', [])) or 'aucun'}",
        f"- Diagnostics : `{json.dumps(report.get('campaign', {}).get('diagnoses', {}), ensure_ascii=False)}`",
        f"- Statuts techniques : `{json.dumps(report.get('campaign', {}).get('technical_statuses', {}), ensure_ascii=False)}`",
        f"- Verdicts : `{json.dumps(report.get('campaign', {}).get('evaluation_verdicts', {}), ensure_ascii=False)}`",
        "", "## Interprétation", "",
        "Le taux de réussite technique des tests ne prouve pas à lui seul qu'une réparation est correcte. "
        "Les métriques M1 à M4 évaluent séparément la qualité du diagnostic et de la réparation. "
        "Un verdict pending_review indique qu'une comparaison indépendante reste à faire. "
        "Une métrique sans dénominateur exploitable doit rester `N/A`, et non être assimilée à zéro.",
        "",
        "Les résultats de ce rapport proviennent exclusivement des exécutions sauvegardées. "
        "Aucun appel au modèle n'est effectué pendant la génération du rapport.",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, csv_path, md_path
