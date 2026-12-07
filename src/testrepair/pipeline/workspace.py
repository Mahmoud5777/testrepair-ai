"""Materialize validated files in a disposable workspace."""

from pathlib import Path, PurePosixPath

from contracts.models import FileContent

try:
    from ntpath import isreserved as _is_reserved_windows_path
except ImportError:  # Python 3.11 and 3.12
    from pathlib import PureWindowsPath

    def _is_reserved_windows_path(path: str) -> bool:
        return PureWindowsPath(path).is_reserved()


def write_files(root: Path, files: tuple[FileContent, ...]) -> None:
    root = root.resolve()
    for file in files:
        relative = PurePosixPath(file.path)
        if (
            relative.is_absolute() or not relative.parts or ".." in relative.parts
            or "\\" in file.path or ":" in file.path or _is_reserved_windows_path(file.path)
        ):
            raise ValueError(f"Unsafe workspace path: {file.path!r}")
        destination = root.joinpath(*relative.parts)
        if destination.resolve() != destination:
            raise ValueError(f"Linked workspace path: {file.path!r}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(file.content, encoding="utf-8", newline="\n")
