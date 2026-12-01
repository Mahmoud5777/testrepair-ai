"""Materialize validated files in a disposable workspace."""

from pathlib import Path

from contracts.models import FileContent


def write_files(root: Path, files: tuple[FileContent, ...]) -> None:
    for file in files:
        destination = root / file.path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(file.content, encoding="utf-8", newline="\n")
