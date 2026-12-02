"""CLI to generate the final P1/P2 campaign report from saved run results."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from reporting import build_report, export_report, load_labels, load_results


def main() -> int:
    parser = argparse.ArgumentParser(description="Génère les rapports d'évaluation P1/P2.")
    parser.add_argument("--results", required=True, help="JSON array, {results:[...]}, or JSONL")
    parser.add_argument("--labels", nargs="+", required=True,
                        help="Fichiers de vérité terrain, par ex. labels_b5.json labels_b6.json")
    parser.add_argument("--output", default="reports/campaign",
                        help="Dossier de sortie (défaut: reports/campaign)")
    args = parser.parse_args()

    results = load_results(args.results)
    labels = load_labels(args.labels)
    report = build_report(results, labels)
    paths = export_report(report, args.output)
    print(f"Exécutions chargées : {len(results)}")
    print(f"Labels chargés : {len(labels)}")
    for path in paths:
        print(f"Généré : {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
