"""Command-line interface for comparing saved campaign results."""

import argparse
import json
from pathlib import Path

from .reporting import build_report, export_report, load_labels, load_results


def add_report_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--results", required=True, help="Pipeline results directory, JSON array or JSONL")
    parser.add_argument("--selection", type=Path, help="JSON list of relative final result paths")
    parser.add_argument("--labels", nargs="+", required=True,
                        help="Fichiers de référence, par exemple evaluation/labels.json")
    parser.add_argument("--reviews", type=Path, help="JSON map from run_id to correct, incorrect or weakened")
    parser.add_argument("--output", default="reports/campaign",
                        help="Dossier de sortie (défaut: reports/campaign)")


def run_report(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    results = load_results(args.results, args.selection)
    labels = load_labels(args.labels)
    if args.reviews:
        reviews = json.loads(args.reviews.read_text(encoding="utf-8-sig"))
        if not isinstance(reviews, dict) or any(
            type(value) is not bool and value not in ("correct", "incorrect", "weakened")
            for value in reviews.values()
        ):
            parser.error("--reviews must map run IDs to a review verdict")
        unknown = set(reviews) - {row.get("run_id") for row in results}
        if unknown:
            parser.error(f"Unknown run IDs in --reviews: {', '.join(sorted(unknown))}")
        for row in results:
            if row.get("run_id") in reviews:
                row["reference_equivalent"] = reviews[row["run_id"]]
    report = build_report(results, labels)
    paths = export_report(report, args.output)
    print(f"Exécutions chargées : {len(results)}")
    print(f"Labels chargés : {len(labels)}")
    for path in paths:
        print(f"Généré : {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Génère les rapports d’évaluation P1/P2.")
    add_report_arguments(parser)
    return run_report(parser.parse_args(argv), parser)
