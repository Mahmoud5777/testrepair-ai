"""Read commit history and working-tree state from local Git metadata."""

import os
import re
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from threading import Thread

from testrepair.pipeline.git_diff import git_environment
from testrepair.redaction import SecretRedactor

from .project_detector import project_directory

_OUTPUT_LIMIT = 2 * 1024 * 1024
_TIMEOUT = 15
_COMMIT = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_FILTER_KEY = re.compile(rb"filter\.[^=\r\n]+\.(?:clean|process|smudge|required)")
_HUNK = re.compile(rb"(?m)^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n")
_CONFIG_NAME = re.compile(r"(?:^|[_.-])(?:config(?:uration)?s?|settings|secrets?|credentials?|conf|env)(?:$|[_.-])")
_SENSITIVE_LINE = re.compile(r"(?i)\b[\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*['\"]?\s*[:=]")


@dataclass(frozen=True)
class GitCommit:
    commit: str
    committed_at: str
    subject: str


@dataclass(frozen=True)
class WorkingTreeChange:
    path: str
    index_status: str
    worktree_status: str
    old_path: str | None = None


@dataclass(frozen=True)
class DiffHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]


@dataclass(frozen=True)
class CommitChange:
    path: str
    status: str
    old_path: str | None = None
    hunks: list[DiffHunk] = field(default_factory=list)
    content_omitted: bool = False


@dataclass(frozen=True)
class GitComparison:
    requested_base: str | None
    requested_head: str | None
    base_ref: str | None = None
    head_ref: str | None = None
    status: str = "unavailable"
    changed_files: list[CommitChange] = field(default_factory=list)


@dataclass
class GitInspection:
    status: str
    is_repository: bool | None
    comparison: GitComparison
    repository_root: str | None = None
    project_subdirectory: str | None = None
    metadata_directories: list[str] = field(default_factory=list)
    branch: str | None = None
    current_commit: str | None = None
    shallow: bool | None = None
    working_tree_status: str = "unknown"
    local_changes: list[WorkingTreeChange] = field(default_factory=list)
    untracked_files: list[str] = field(default_factory=list)
    ignored_files: list[str] = field(default_factory=list)
    recent_commits: list[GitCommit] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence_reduced: bool = False


class _GitReadError(RuntimeError):
    pass


@dataclass(frozen=True)
class _Output:
    code: int
    data: bytes
    truncated: bool = False


def _decode(raw: bytes) -> str:
    return raw.decode("utf-8", errors="backslashreplace")


def _git_executable(target: Path) -> Path | None:
    filename = "git.exe" if os.name == "nt" else "git"
    for directory in os.get_exec_path():
        path = Path(directory.strip('"'))
        if not path.is_absolute():
            continue
        try:
            candidate = (path / filename).resolve(strict=True)
            if not candidate.is_relative_to(target) and candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
        except (OSError, RuntimeError, ValueError):
            continue
    return None


class _Git:
    def __init__(self, target: Path, executable: Path) -> None:
        self.command = [
            str(executable), "--no-pager", "-C", str(target),
            "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
            "-c", f"core.hooksPath={os.devnull}", "-c", "diff.autoRefreshIndex=false",
        ]
        self.cwd = executable.parent
        # Preserve ordinary Git settings such as autocrlf and global ignore files.
        self.environment = git_environment(target, isolated=False)
        self.environment.update(
            GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
            GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1",
        )

    def run(self, *arguments: str) -> _Output:
        output = []

        def read(pipe) -> None:
            try:
                output.append(pipe.read(_OUTPUT_LIMIT + 1))
            except OSError:
                pass

        try:
            with subprocess.Popen(
                [*self.command, *arguments], cwd=self.cwd, env=self.environment,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            ) as process:
                reader = Thread(target=read, args=(process.stdout,), daemon=True)
                reader.start()
                reader.join(_TIMEOUT)
                if reader.is_alive():
                    process.kill()
                    reader.join()
                    raise _GitReadError("Git command timed out.")
                if not output:
                    process.kill()
                    raise _GitReadError("Could not read Git command output.")
                data = output[0]
                if len(data) > _OUTPUT_LIMIT:
                    process.kill()
                    return _Output(process.wait(), b"", truncated=True)
                try:
                    return _Output(process.wait(timeout=_TIMEOUT), data)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise _GitReadError("Git command timed out.") from None
        except (OSError, ValueError):
            raise _GitReadError("Could not start Git.") from None


def _marker(root: Path) -> Path | None:
    ceilings = set()
    for entry in os.getenv("GIT_CEILING_DIRECTORIES", "").split(os.pathsep):
        directory = Path(entry)
        if directory.is_absolute():
            try:
                ceilings.add(directory.resolve())
            except (OSError, RuntimeError, ValueError):
                continue
    for parent in (root, *root.parents):
        if parent != root and parent in ceilings:
            break
        marker = parent / ".git"
        if marker.exists() or marker.is_symlink():
            return parent
    if (root / "HEAD").is_file() and (root / "objects").is_dir() and (root / "refs").is_dir():
        return root
    return None


def _resolve(git: _Git, ref: str) -> str | None:
    if not ref or len(ref) > 512 or any(ord(char) < 32 for char in ref):
        return None
    result = git.run("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    data = result.data.strip()
    return data.decode("ascii") if result.code == 0 and _COMMIT.fullmatch(data) else None


def _filter_overrides(git: _Git) -> list[str]:
    result = git.run("config", "--includes", "-z", "--name-only", "--get-regexp",
                     r"^filter\..*\.(clean|process|smudge|required)$")
    if result.truncated or result.code not in {0, 1}:
        raise _GitReadError("Could not check external filters before reading the working tree.")
    overrides = []
    for key in dict.fromkeys(result.data.rstrip(b"\0").split(b"\0")):
        if not key:
            continue
        if not _FILTER_KEY.fullmatch(key):
            raise _GitReadError("Could not safely disable a configured Git filter.")
        try:
            name = key.decode("utf-8")
        except UnicodeDecodeError:
            raise _GitReadError("Could not safely decode a configured Git filter name.") from None
        value = "false" if key.endswith(b".required") else ""
        overrides.extend(("-c", f"{name}={value}"))
    return overrides


def _status(git: _Git, data: GitInspection) -> None:
    result = git.run(
        *_filter_overrides(git), "status", "--porcelain=v1", "-z", "--untracked-files=all",
        "--ignored=matching", "--ignore-submodules=all", "--", ".",
    )
    if result.truncated:
        raise _GitReadError("Git working-tree listing exceeded the inspection limit.")
    if result.code != 0:
        raise _GitReadError("Git could not read the working tree or index.")
    fields = iter(result.data.rstrip(b"\0").split(b"\0"))
    for item in fields:
        if not item:
            continue
        status, path = _decode(item[:2]), _decode(item[3:])
        if status == "??":
            data.untracked_files.append(path)
        elif status == "!!":
            data.ignored_files.append(path)
        else:
            original = _decode(next(fields)) if any(code in status for code in "RC") else None
            data.local_changes.append(WorkingTreeChange(path, status[0], status[1], original))
    data.working_tree_status = "dirty" if data.local_changes or data.untracked_files else "clean"


def _commits(git: _Git, commit: str, redact: SecretRedactor) -> list[GitCommit]:
    result = git.run("log", "-10", "--no-notes", "--no-show-signature", "-z",
                     "--format=%H%x00%cI%x00%s", commit, "--")
    if result.code != 0 or result.truncated:
        raise _GitReadError("Git could not read the recent commit history.")
    fields = result.data.rstrip(b"\0").split(b"\0") if result.data else []
    if len(fields) % 3 == 2:
        # The last commit may have an empty subject.
        fields.append(b"")
    commits = []
    for index in range(0, len(fields), 3):
        sha, timestamp, subject = fields[index:index + 3]
        commits.append(GitCommit(_decode(sha), _decode(timestamp), redact.text(_decode(subject))))
    return commits


def _changes(output: bytes, *, raw: bool) -> list[CommitChange]:
    if not output:
        return []
    fields = iter(output.rstrip(b"\0").split(b"\0"))
    changes = []
    for record in fields:
        status = (record.rsplit(b" ", 1)[-1] if raw else record).decode("ascii")
        path = _decode(next(fields))
        original = None
        if status.startswith(("R", "C")):
            original, path = path, _decode(next(fields))
        changes.append(CommitChange(path, status, original))
    return changes


def _show_source(path: str) -> bool:
    candidate = PurePosixPath(path.lower())
    return (
        candidate.suffix in {".py", ".pyi", ".java"}
        and candidate.name not in {"setup.py", "conftest.py"}
        and not any(_CONFIG_NAME.search(part) for part in candidate.parts)
    )


def _hunks(section: bytes, *, show_lines: bool, redact: SecretRedactor) -> list[DiffHunk]:
    hunks = []
    headers = list(_HUNK.finditer(section))
    for index, header in enumerate(headers):
        lines = []
        if show_lines:
            end = headers[index + 1].start() if index + 1 < len(headers) else len(section)
            for entry in section[header.end():end].split(b"\n"):
                if entry.startswith((b" ", b"+", b"-", b"\\")):
                    line = _decode(entry)
                    lines.append(f"{line[0]}[REDACTED]" if _SENSITIVE_LINE.search(line) else redact.text(line))
        hunks.append(DiffHunk(int(header[1]), int(header[2] or 1), int(header[3]), int(header[4] or 1), lines))
    return hunks


def _compare(git: _Git, data: GitInspection, redact: SecretRedactor) -> None:
    compare = data.comparison
    head = _resolve(git, compare.requested_head) if compare.requested_head is not None else data.current_commit
    base = _resolve(git, compare.requested_base) if compare.requested_base is not None else (
        _resolve(git, f"{head}^1") if head is not None else None
    )
    for option, requested, resolved in (
        ("--head", compare.requested_head, head), ("--base", compare.requested_base, base),
    ):
        if requested is not None and resolved is None:
            data.warnings.append(f"Could not resolve {option} to a local commit.")
    if head is None or base is None:
        invalid = (
            (compare.requested_head is not None and head is None)
            or (compare.requested_base is not None and base is None)
        )
        data.comparison = replace(compare, base_ref=base, head_ref=head,
                                  status="invalid_reference" if invalid else "unavailable")
        if not invalid:
            data.warnings.append("No local commit pair is available for historical comparison.")
        return
    data.comparison = replace(compare, base_ref=base, head_ref=head)
    options = (
        "--no-ext-diff", "--no-textconv", "--no-color", "--submodule=short",
        "--ignore-submodules=dirty", "--find-renames", "--no-relative",
    )
    result = git.run("diff", "--patch-with-raw", "-z", *options, "--word-diff=none",
                     "--output-indicator-new=+", "--output-indicator-old=-", "--output-indicator-context= ",
                     base, head, "--", ".")
    if result.truncated:
        fallback = git.run("diff", "--name-status", "-z", *options, base, head, "--", ".")
        changes = _changes(fallback.data, raw=False) if fallback.code == 0 and not fallback.truncated else []
        data.comparison = replace(data.comparison, status="truncated", changed_files=[
            replace(change, content_omitted=True) for change in changes
        ])
        data.warnings.append("Git diff exceeded the inspection limit. Hunk text was not retained.")
        return
    if result.code != 0:
        raise _GitReadError("Git could not compare the selected commits.")
    if not result.data:
        data.comparison = replace(data.comparison, status="available")
        return
    records, separator, patch = result.data.partition(b"\0\0")
    changes = _changes(records, raw=True)
    sections = re.split(rb"(?m)^diff --git ", patch)[1:]
    if not separator or len(sections) != len(changes):
        data.comparison = replace(data.comparison, status="truncated", changed_files=[
            replace(change, content_omitted=True) for change in changes
        ])
        data.warnings.append("Git diff does not expose identifiable hunks for every file.")
        return
    changed_files = []
    for change, section in zip(changes, sections, strict=True):
        show_lines = all(_show_source(path) for path in (change.path, change.old_path) if path is not None)
        changed_files.append(replace(
            change, hunks=_hunks(section, show_lines=show_lines, redact=redact), content_omitted=not show_lines,
        ))
    data.comparison = replace(data.comparison, status="available", changed_files=changed_files)


class GitAnalyzer:
    def inspect(
        self, path: Path | str, *, base: str | None = None, head: str | None = None,
        include_history: bool = True,
    ) -> GitInspection:
        root = project_directory(path)
        data = GitInspection("not_git", False, GitComparison(base, head), working_tree_status="not_applicable")
        marker = _marker(root)
        if marker is None:
            data.confidence_reduced = True
            data.warnings.append("No Git repository found. Historical comparison is unavailable and confidence may be reduced.")
            return data
        data.repository_root = str(marker)
        data.is_repository = None
        data.working_tree_status = "unknown"
        data.confidence_reduced = True
        executable = _git_executable(marker)
        if executable is None:
            data.status = "unavailable"
            data.warnings.append("Git is unavailable on a trusted absolute PATH entry.")
            return data
        git = _Git(root, executable)
        try:
            result = git.run("rev-parse", "--path-format=absolute", "--show-toplevel",
                             "--absolute-git-dir", "--git-common-dir")
            paths = result.data.decode("utf-8", errors="surrogateescape").splitlines()
            if result.code != 0 or len(paths) != 3:
                bare = git.run("rev-parse", "--is-bare-repository")
                if bare.code == 0 and bare.data.strip() == b"true":
                    data.status = "bare"
                    data.is_repository = True
                    data.warnings.append("Git repository has no working tree.")
                    return data
                raise _GitReadError("Git working-tree metadata is invalid, incomplete, or not accessible.")
            repository, git_dir, common_dir = [Path(value).resolve() for value in paths]
            if not root.is_relative_to(repository):
                raise _GitReadError("Git working tree is outside the inspected path.")
        except (OSError, RuntimeError, ValueError) as exc:
            data.status = "invalid"
            data.warnings.append(str(exc) if isinstance(exc, _GitReadError) else "Could not resolve Git metadata paths.")
            return data
        data.is_repository = True
        data.repository_root = str(repository)
        data.project_subdirectory = root.relative_to(repository).as_posix()
        data.metadata_directories = sorted({str(git_dir), str(common_dir)})
        data.status = "ready"
        redact = SecretRedactor()
        try:
            branch = git.run("symbolic-ref", "--quiet", "--short", "HEAD")
            data.branch = _decode(branch.data.rstrip(b"\n")) if branch.code == 0 else None
            data.current_commit = _resolve(git, "HEAD")
            shallow = git.run("rev-parse", "--is-shallow-repository")
            if shallow.code == 0 and shallow.data.strip() in {b"true", b"false"}:
                data.shallow = shallow.data.strip() == b"true"
            _status(git, data)
        except (_GitReadError, StopIteration, IndexError) as exc:
            data.status = "incomplete"
            data.warnings.append(str(exc) if isinstance(exc, _GitReadError) else "Could not parse Git working-tree status.")
        if data.current_commit is None:
            if data.status == "ready":
                data.status = "unborn" if data.branch else "incomplete"
            data.warnings.append("No readable HEAD commit is available.")
        elif include_history:
            try:
                data.recent_commits = _commits(git, data.current_commit, redact)
            except (_GitReadError, ValueError):
                data.status = "incomplete"
                data.warnings.append("Git could not read the recent commit history.")
        if include_history:
            try:
                _compare(git, data, redact)
            except (_GitReadError, StopIteration, ValueError):
                data.warnings.append("Git could not read the requested commit comparison.")
        data.confidence_reduced = data.status != "ready" or (
            include_history and data.comparison.status != "available"
        )
        return data
