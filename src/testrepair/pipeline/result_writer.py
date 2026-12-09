"""Write the public result and evidence using stable relative paths."""

import json
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from contracts.models import AnalysisRecord, ModelSettings, RepairContext, RunResult

from testrepair.redaction import SecretRedactor


def write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        content = json.dumps(SecretRedactor().value(data), ensure_ascii=False, indent=2, allow_nan=False)
        temporary.write_text(content + "\n", encoding="utf-8", newline="\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_text(path: Path, text: str) -> None:
    path.write_text(SecretRedactor().text(text), encoding="utf-8", newline="\n")


def save_analysis(
    directory: Path, settings: ModelSettings, context: RepairContext,
    analysis: AnalysisRecord | None, error: str | None,
) -> None:
    write_json(directory / "analysis.json", {
        "settings": asdict(settings),
        "context": asdict(context),
        "analysis": asdict(analysis) if analysis is not None else None,
        "error": error,
    })


def save_result(run_directory: Path, attempt_directory: Path, result: RunResult) -> None:
    data = asdict(result)
    write_json(attempt_directory / "result.json", data)
    write_json(run_directory / "result.json", data)
