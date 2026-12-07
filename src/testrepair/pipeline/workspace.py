"""Materialize validated files in a disposable workspace."""

from pathlib import Path, PurePosixPath, PureWindowsPath

from contracts.models import FileContent


def write_files(root: Path, files: tuple[FileContent, ...]) -> None:
    root = root.resolve()
    for file in files:
        relative = PurePosixPath(file.path)
        if (
            relative.is_absolute() or not relative.parts or ".." in relative.parts
            or "\\" in file.path or ":" in file.path or PureWindowsPath(file.path).is_reserved()
        ):
            raise ValueError(f"Unsafe workspace path: {file.path!r}")
        destination = root.joinpath(*relative.parts)
        if destination.resolve() != destination:
            raise ValueError(f"Linked workspace path: {file.path!r}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(file.content, encoding="utf-8", newline="\n")
