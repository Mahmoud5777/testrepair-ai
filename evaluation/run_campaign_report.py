"""CLI to generate the final P1/P2 campaign report from saved run results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from reporting import build_report, export_report, load_labels, load_results


def main() -> int:
    parser = argparse.ArgumentParser(description="Génère les rapports d'évaluation P1/P2.")
    parser.add_argument("--results", required=True, help="Pipeline results directory, JSON array or JSONL")
    parser.add_argument("--labels", nargs="+", required=True,
                        help="Fichiers de vérité terrain, par ex. labels_b5.json labels_b6.json")
    parser.add_argument("--reviews", type=Path, help="JSON object from run_id to true or false")
    parser.add_argument("--output", default="reports/campaign",
                        help="Dossier de sortie (défaut: reports/campaign)")
    args = parser.parse_args()

    results = load_results(args.results)
    labels = load_labels(args.labels)
    if args.reviews:
        reviews = json.loads(args.reviews.read_text(encoding="utf-8"))
        if not isinstance(reviews, dict) or any(type(value) is not bool for value in reviews.values()):
            parser.error("--reviews must map run IDs to true or false")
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


if __name__ == "__main__":
    raise SystemExit(main())
