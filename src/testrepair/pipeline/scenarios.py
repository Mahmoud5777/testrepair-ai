"""Load versioned snapshots using a fixed public directory layout."""

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from contracts.models import FileContent

from .languages import PYTHON, TestLanguage, get_language

SCENARIO_ID = re.compile(r"S[0-9]{2}")
FILE_PATH = PYTHON._source_path  # kept for backward compatibility


class ScenarioError(ValueError):
    """The scenario is missing public files or has an invalid layout."""


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    requirements: str
    before_files: tuple[FileContent, ...]
    after_files: tuple[FileContent, ...]
    test_files: tuple[FileContent, ...]
    allowed_test_files: frozenset[str]
    language: TestLanguage = PYTHON


def _read_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ScenarioError(f"Expected a regular file: {path}")
    return path.read_text(encoding="utf-8-sig")


def _read_tree(
    root: Path, language: TestLanguage = PYTHON, *, tests: bool = False,
) -> tuple[FileContent, ...]:
    if root.is_symlink() or not root.is_dir():
        raise ScenarioError(f"Expected a regular directory: {root}")
    files = []
    candidates = sorted(
        path for path in root.rglob("*")
        if path.is_file() and (
            path.suffix == language.source_suffix
            or (not tests and path.relative_to(root).as_posix() in language.extra_source_files)
        )
    )
    for path in candidates:
        relative = path.relative_to(root).as_posix()
        if not language.valid_source_path(relative):
            raise ScenarioError(f"Invalid {language.display} file path: {relative}")
        if any((root / parent).is_symlink() for parent in PurePosixPath(relative).parents):
            raise ScenarioError(f"Symlink in {language.display} file path: {relative}")
        if not tests and (reason := language.forbidden_source_path(relative)):
            raise ScenarioError(reason)
        if path.name == "conftest.py":
            raise ScenarioError("Scenario files cannot install pytest hooks with conftest.py")
        public_path = language.public_test_path(relative) if tests else relative
        files.append(FileContent(public_path, _read_file(path)))
    if not files:
        raise ScenarioError(f"No {language.display} files in {root}")
    return tuple(files)


def load_scenario(path: Path) -> Scenario:
    if path.is_symlink() or not SCENARIO_ID.fullmatch(path.name):
        raise ScenarioError(f"Expected a scenario directory named Snn: {path}")
    try:
        manifest = json.loads(_read_file(path / "manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("scenario_id") != path.name:
            raise ScenarioError(f"Scenario ID must match the directory name: {path.name}")
        language = get_language(manifest.get("language"))
        requirements = _read_file(path / "requirements.md")
        if not requirements.strip():
            raise ScenarioError("Target requirements cannot be empty")
        before = _read_tree(path / "before", language)
        after = _read_tree(path / "after", language)
        tests = _read_tree(path / "tests", language, tests=True)
        available_tests = {file.path for file in tests if language.is_test_file(file.path)}
        allowed = manifest.get("allowed_test_files")
        if (
            not isinstance(allowed, list) or not allowed
            or any(not isinstance(name, str) or name not in available_tests for name in allowed)
            or len(set(allowed)) != len(allowed)
        ):
            raise ScenarioError(f"allowed_test_files must list distinct existing {language.test_dir_hint} files")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScenarioError(f"Cannot read scenario {path.name}: {exc}") from exc
    return Scenario(path.name, requirements, before, after, tests, frozenset(allowed), language)
