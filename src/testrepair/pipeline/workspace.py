"""Materialize benchmark files or copy the current state of an external project."""

import os
import shutil
import stat
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath, PureWindowsPath

from contracts.models import FileContent

from .control import checkpoint

try:
    from ntpath import isreserved as _is_reserved_windows_path
except ImportError:  # Python 3.11 and 3.12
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


_CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".gradle"}


def is_link(info: os.stat_result) -> bool:
    """Also recognize Windows junctions and other reparse points."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def workspace_identity(path: Path) -> tuple[int, int]:
    info = path.lstat()
    if path.resolve() != path or is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("The workspace is not an unlinked directory.")
    return info.st_dev, info.st_ino


def workspace_fingerprint(root: Path) -> str:
    """Bind a copy to its relative paths and regular file contents."""
    identity = workspace_identity(root)
    digest = sha256()
    pending = [root]
    while pending:
        directory = pending.pop()
        workspace_identity(directory)
        with os.scandir(directory) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                path = Path(entry.path)
                info = path.lstat()
                relative = path.relative_to(root).as_posix().encode("utf-8", "surrogatepass")
                if is_link(info):
                    raise ValueError("The workspace contains a link or reparse point.")
                if stat.S_ISDIR(info.st_mode):
                    digest.update(b"d\0" + relative + b"\0")
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    with path.open("rb") as stream:
                        actual = os.fstat(stream.fileno())
                        if (actual.st_dev, actual.st_ino) != (info.st_dev, info.st_ino):
                            raise ValueError("A workspace file changed during fingerprinting.")
                        content = file_digest(stream, "sha256").digest()
                        after = os.fstat(stream.fileno())
                        if (actual.st_mtime_ns, actual.st_size) != (after.st_mtime_ns, after.st_size):
                            raise ValueError("A workspace file changed during fingerprinting.")
                    digest.update(b"f\0" + relative + b"\0" + content)
                else:
                    raise ValueError("The workspace contains a non-regular or shared file.")
    if workspace_identity(root) != identity:
        raise ValueError("The workspace identity changed during fingerprinting.")
    return digest.hexdigest()


def workspace_exclusions(patterns: tuple[str, ...]) -> tuple[str, ...]:
    normalized = []
    for pattern in patterns:
        glob = pattern.replace("\\", "/").rstrip("/")
        if not glob or glob.startswith("/") or PureWindowsPath(glob).drive or ".." in glob.split("/"):
            raise ValueError("Workspace exclusions must be glob patterns relative to the project.")
        normalized.append(glob)
    return tuple(normalized)


class ControlledWorkspace:
    """Own one external project copy and report its lifecycle."""

    def __init__(
        self, original: Path, path: Path, *, patterns: tuple[str, ...] = (),
        default_excludes: bool = True, keep: bool = False,
    ) -> None:
        self.original = original
        self.path = path
        self.patterns = patterns
        self.default_excludes = default_excludes
        self.keep = keep
        self.created_at: str | None = None
        self.cleanup_status = "not_created"
        self.cleanup_error: str | None = None
        self.excluded: dict[str, str] = {}
        self.copied_files = 0
        self.copied_bytes = 0
        self.snapshot_sha256: str | None = None
        self._identity: tuple[int, int] | None = None

    def _excluded(self, relative: str, source: Path, *, directory: bool) -> str | None:
        name = source.name.casefold()
        if name == ".git":
            return "git_metadata"
        if any(fnmatchcase(relative, pattern) for pattern in self.patterns):
            return "configured"
        if self.default_excludes and directory:
            if name in _CACHE_DIRS:
                return "cache"
            if (source / "pyvenv.cfg").is_file():
                return "python_environment"
        return None

    def _copy(self) -> None:
        pending = [(self.original, self.path)]
        while pending:
            directory, destination = pending.pop()
            if is_link(directory.lstat()):
                raise ValueError("A project directory became a link while preparing the workspace.")
            with os.scandir(directory) as entries:
                for entry in entries:
                    checkpoint()
                    source = Path(entry.path)
                    relative = source.relative_to(self.original).as_posix()
                    info = entry.stat(follow_symlinks=False)
                    linked = is_link(info)
                    folder = not linked and stat.S_ISDIR(info.st_mode)
                    reason = self._excluded(relative, source, directory=folder)
                    if reason is not None:
                        self.excluded[relative] = reason
                        continue
                    if linked:
                        raise ValueError(f"Workspace source contains a link or reparse point. Exclude it explicitly: {relative}")
                    target = destination / entry.name
                    if folder:
                        target.mkdir()
                        pending.append((source, target))
                    elif stat.S_ISREG(info.st_mode):
                        shutil.copy2(source, target, follow_symlinks=False)
                        if is_link(target.lstat()):
                            raise ValueError(f"A project file became a link during the copy: {relative}")
                        self.copied_files += 1
                        self.copied_bytes += info.st_size
                    else:
                        raise ValueError(f"Workspace source contains a non-regular file. Exclude it explicitly: {relative}")

    def __enter__(self) -> "ControlledWorkspace":
        if (
            self.path.resolve() != self.path
            or self.path.is_relative_to(self.original)
            or self.original.is_relative_to(self.path)
        ):
            raise ValueError("The workspace must be a separate directory outside the original project.")
        self.path.mkdir(mode=0o700)
        self._identity = workspace_identity(self.path)
        self.created_at = datetime.now(UTC).isoformat()
        try:
            self._copy()
        except BaseException:
            self._cleanup()
            raise
        return self

    def __exit__(self, *_exception) -> None:
        self._cleanup(retain=self.keep)

    def verify_identity(self) -> tuple[int, int]:
        identity = workspace_identity(self.path)
        if identity != self._identity:
            raise ValueError("The workspace directory changed identity.")
        return identity

    def _cleanup(self, *, retain: bool = False) -> None:
        try:
            try:
                self.verify_identity()
            except ValueError:
                self.cleanup_status = "cleanup_failed"
                self.cleanup_error = "The workspace directory changed identity. Cleanup was skipped."
                return
            if retain:
                self.cleanup_status = "retained"
                return
            shutil.rmtree(self.path)
        except FileNotFoundError:
            if self.path.exists() or self.path.is_symlink():
                self.cleanup_status = "cleanup_failed"
                self.cleanup_error = "The workspace could not be fully removed."
                return
        except (OSError, RuntimeError):
            self.cleanup_status = "cleanup_failed"
            self.cleanup_error = "The workspace could not be fully removed."
            return
        self.cleanup_status = "removed"

    def metadata(self) -> dict:
        return {
            "mode": "copy", "original_path": str(self.original), "path": str(self.path),
            "created_at": self.created_at, "cleanup_status": self.cleanup_status, "cleanup_error": self.cleanup_error,
            "copied_files": self.copied_files, "copied_bytes": self.copied_bytes,
            "default_excludes": self.default_excludes, "exclude_patterns": list(self.patterns),
            "excluded_paths": dict(sorted(self.excluded.items())),
            "snapshot_sha256": self.snapshot_sha256,
        }
