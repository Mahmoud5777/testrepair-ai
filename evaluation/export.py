"""JSON/CSV exports for run records and evaluation verdicts."""
from __future__ import annotations
import csv, json
from pathlib import Path

def export_results(records: list[dict], output_dir: str | Path = "results") -> tuple[Path, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "evaluation_results.json"
    csv_path = out / "evaluation_results.csv"
    json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = sorted({key for row in records for key in row})
    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in records:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    return json_path, csv_path
