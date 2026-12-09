"""Collect bounded, traceable requirement excerpts from project documentation."""

import os
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
from itertools import islice
from pathlib import Path

from testrepair.pipeline.workspace import is_link
from testrepair.redaction import SecretRedactor

from .project_detector import project_directory

_FORMATS = {".md", ".markdown", ".txt"}
DEFAULT_GLOBS = ("readme*", "requirements.md", "requirements.markdown", "spec*") + tuple(
    f"{directory}/**/*{extension}"
    for directory in ("docs", "specs", "requirements") for extension in sorted(_FORMATS)
)
_EXCLUDED = {
    "__pycache__", "_build", "build", "cache", "dist", "env", "generated", "htmlcov",
    "node_modules", "out", "output", "reports", "results", "site", "site-packages", "target", "venv",
}
_PRIVATE_NAME = re.compile(
    r"(?:^|[_. -])(?:credentials?|secrets?|passwords?|passwd|private[ _-]?keys?|tokens?)(?:[_. -]|$)", re.I,
)
_PRIVATE_VALUE = re.compile(
    r"""(?ix)
    \b[\w-]*(?:password|passwd|passphrase|secret|token|api[_-]?key|access[_-]?key)
       ["'`]?(?:\s*[:=]\s*|\s+is\s+)\S
    | \b(?:https?|postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^/\s@]+:[^/\s@]+@
    | \b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|(?:AKIA|ASIA)[A-Z0-9]{16}
      |eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,})\b
    """
)
_SECTION = re.compile(
    r"\b(?:requirements?|specifications?|acceptance criteria|expected behavio[u]?r|"
    r"exigences?|spécifications?|critères d.acceptation|comportement attendu)\b", re.I,
)
_NORMATIVE = re.compile(r"\b(?:must|shall|required to|should|doit|doivent|devra|devront|il faut)\b", re.I)
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_BULLET = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MAX_SCANNED = 10_000
_MAX_EXCERPT = 1_200


@dataclass(frozen=True)
class Requirement:
    id: str
    source_file: str
    relative_path: str
    section: str | None
    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True)
class RequirementsCollection:
    status: str
    items: tuple[Requirement, ...]
    warnings: tuple[str, ...]


def _patterns(globs: tuple[str, ...]) -> set[tuple[str, ...]]:
    patterns = set()
    for glob in globs:
        parts = tuple(glob.casefold().replace("\\", "/").split("/"))
        if len(glob) > 260 or len(parts) > 16 or ":" in glob or any(
            part in {"", ".", ".."} or _CONTROL.search(part) for part in parts
        ):
            raise ValueError("Requirement globs must be relative to the project.")
        patterns.add(parts)
    return patterns


def _descend(patterns: set[tuple[str, ...]], name: str) -> set[tuple[str, ...]]:
    matched = set()
    for parts in patterns:
        # A recursive glob may consume this directory or match zero components.
        for index, part in enumerate(parts):
            if part == "**":
                matched.add(parts[index:])
            else:
                if fnmatchcase(name, part):
                    matched.add(parts[index + 1:])
                break
    return matched


def _candidates(root: Path, patterns: set[tuple[str, ...]], warnings: set[str]) -> Iterator[Path]:
    pending = [(root, patterns)]
    remaining = _MAX_SCANNED
    while pending:
        directory, globs = pending.pop()
        try:
            if is_link(directory.lstat()) or directory.resolve() != directory:
                continue
            with os.scandir(directory) as stream:
                entries = list(islice(stream, remaining + 1))
            if len(entries) > remaining:
                warnings.add("Limite de parcours des fichiers documentaires atteinte.")
                return
            remaining -= len(entries)
        except (OSError, RuntimeError):
            warnings.add("Un répertoire documentaire est inaccessible.")
            continue
        folders = []
        for entry in sorted(entries, key=lambda item: (item.name.casefold(), item.name)):
            name = entry.name.casefold()
            if name.startswith(".") or name in _EXCLUDED or _PRIVATE_NAME.search(name):
                continue
            next_globs = _descend(globs, name)
            if not next_globs:
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                warnings.add("Un fichier documentaire est inaccessible.")
                continue
            if is_link(info):
                continue
            path = Path(entry.path)
            if stat.S_ISDIR(info.st_mode) and any(next_globs):
                folders.append((path, next_globs))
            elif stat.S_ISREG(info.st_mode) and (() in next_globs or ("**",) in next_globs):
                yield path
        pending.extend(reversed(folders))


def sensitive_text(text: str, redact: SecretRedactor) -> bool:
    return _PRIVATE_VALUE.search(text) is not None or redact.text(text) != text


def _document_lines(body: str, *, markdown: bool) -> Iterator[tuple[int, str]]:
    block = None
    for number, line in enumerate(body.splitlines(), 1):
        stripped = line.strip()
        fence = _FENCE.match(line) if markdown else None
        if block is not None:
            if block in {"---", "+++"} and stripped == block:
                block = None
            elif block == "key" and "-----END " in stripped and "PRIVATE KEY-----" in stripped:
                block = None
            elif block == "-->" and "-->" in line:
                block = None
            elif fence and fence[1][0] == block[0] and len(fence[1]) >= len(block) and stripped == fence[1]:
                block = None
            yield number, ""
        elif "-----BEGIN " in stripped and "PRIVATE KEY-----" in stripped:
            block = "key"
            yield number, ""
        elif markdown and "<!--" in line:
            block = None if "-->" in line.partition("<!--")[2] else "-->"
            yield number, ""
        elif markdown and (fence or (number == 1 and stripped in {"---", "+++"})):
            block = fence[1] if fence else stripped
            yield number, ""
        else:
            yield number, line


def _paragraphs(body: str, *, markdown: bool) -> Iterator[tuple[tuple[str, ...], list[tuple[int, str]]]]:
    headings: list[tuple[int, str]] = []
    paragraph = []
    lines = list(_document_lines(body, markdown=markdown))
    for index, (number, line) in enumerate(lines):
        heading = _HEADING.match(line)
        underlined = (
            markdown and line.strip() and not paragraph and index + 1 < len(lines)
            and _UNDERLINE.match(lines[index + 1][1])
        )
        if not line.strip() or heading or underlined or _BULLET.match(line):
            if paragraph:
                yield tuple(name for _, name in headings), paragraph
                paragraph = []
        if heading or underlined:
            level = len(heading[1]) if heading else (1 if lines[index + 1][1].lstrip().startswith("=") else 2)
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading[2].strip() if heading else line.strip()))
        elif line.strip() and not _UNDERLINE.match(line):
            paragraph.append((number, _BULLET.sub("", line, count=1).strip()))
    if paragraph:
        yield tuple(name for _, name in headings), paragraph


class RequirementsCollector:
    def __init__(
        self, globs: tuple[str, ...] = DEFAULT_GLOBS, *, max_file_bytes: int = 128 * 1024,
        max_files: int = 40, max_requirements: int = 50, redact: SecretRedactor | None = None,
    ) -> None:
        if len(globs) > 64 or min(max_file_bytes, max_files, max_requirements) < 1:
            raise ValueError("Invalid requirement collection limits.")
        self.patterns = _patterns(globs)
        self.max_file_bytes = max_file_bytes
        self.max_files = max_files
        self.max_requirements = max_requirements
        self.redact = redact if redact is not None else SecretRedactor()

    def collect(self, path: Path | str, *, source_root: Path | None = None) -> RequirementsCollection:
        root = project_directory(path)
        origin = source_root if source_root is not None else root
        warnings: set[str] = set()
        items: dict[str, Requirement] = {}
        files = (path for path in _candidates(root, self.patterns, warnings) if path.suffix.casefold() in _FORMATS)
        for index, path in enumerate(files):
            if index >= self.max_files:
                warnings.add("Limite du nombre de documents atteinte.")
                break
            relative = path.relative_to(root).as_posix()
            if sensitive_text(relative, self.redact):
                continue
            try:
                info = path.lstat()
                if path.resolve() != path or is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                    continue
                with path.open("rb") as stream:
                    data = stream.read(self.max_file_bytes + 1)
                if len(data) > self.max_file_bytes:
                    warnings.add("Un document dépasse la limite de taille.")
                    continue
                body = data.decode("utf-8-sig")
                if _CONTROL.search(body):
                    raise ValueError("Binary input.")
            except (OSError, RuntimeError, ValueError):
                warnings.add("Un document est illisible ou mal formé.")
                continue
            for headings, paragraph in _paragraphs(body, markdown=path.suffix.casefold() != ".txt"):
                section = " / ".join(headings)
                content = " ".join(text for _, text in paragraph)
                if not content or sensitive_text(section + "\n" + content, self.redact):
                    continue
                is_spec = path.suffix.casefold() != ".txt" and _SECTION.search(path.stem.replace("_", " ").replace("-", " "))
                if not (is_spec or _SECTION.search(section) or _NORMATIVE.search(content)):
                    continue
                if len(content) > _MAX_EXCERPT or len(section) > _MAX_EXCERPT:
                    warnings.add("Un extrait dépasse la limite de taille.")
                    continue
                fingerprint = "\0".join((relative, section, " ".join(content.split())))
                key = "req-" + sha256(fingerprint.encode("utf-8")).hexdigest()[:24]
                if key not in items:
                    if len(items) >= self.max_requirements:
                        warnings.add("Limite du nombre d’exigences atteinte.")
                        return RequirementsCollection("available", tuple(items.values()), tuple(sorted(warnings)))
                    items[key] = Requirement(
                        key, self.redact.text(str(origin / relative)), relative, section or None,
                        paragraph[0][0], paragraph[-1][0], content,
                    )
        if not items:
            warnings.add("Aucune exigence métier exploitable. Le diagnostic peut rester incertain.")
        return RequirementsCollection("available" if items else "unavailable", tuple(items.values()), tuple(sorted(warnings)))
