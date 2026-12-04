"""Load versioned snapshots using a fixed public directory layout."""

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from contracts.models import FileContent

SCENARIO_ID = re.compile(r"S[0-9]{2}")
FILE_PATH = re.compile(r"(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.py")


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


def _read_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ScenarioError(f"Expected a regular file: {path}")
    return path.read_text(encoding="utf-8-sig")


def _read_tree(root: Path, *, tests: bool = False) -> tuple[FileContent, ...]:
    if root.is_symlink() or not root.is_dir():
        raise ScenarioError(f"Expected a regular directory: {root}")
    files = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if not FILE_PATH.fullmatch(relative):
            raise ScenarioError(f"Invalid Python file path: {relative}")
        if any((root / parent).is_symlink() for parent in PurePosixPath(relative).parents):
            raise ScenarioError(f"Symlink in Python file path: {relative}")
        if not tests and PurePosixPath(relative).parts[0] == "tests":
            raise ScenarioError("Source snapshots cannot put files under tests/")
        if path.name == "conftest.py":
            raise ScenarioError("Scenario files cannot install pytest hooks with conftest.py")
        public_path = f"tests/{relative}" if tests else relative
        files.append(FileContent(public_path, _read_file(path)))
    if not files:
        raise ScenarioError(f"No Python files in {root}")
    return tuple(files)


def load_scenario(path: Path) -> Scenario:
    if path.is_symlink() or not SCENARIO_ID.fullmatch(path.name):
        raise ScenarioError(f"Expected a scenario directory named Snn: {path}")
    try:
        manifest = json.loads(_read_file(path / "manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("scenario_id") != path.name:
            raise ScenarioError(f"Scenario ID must match the directory name: {path.name}")
        requirements = _read_file(path / "requirements.md")
        if not requirements.strip():
            raise ScenarioError("Target requirements cannot be empty")
        before = _read_tree(path / "before")
        after = _read_tree(path / "after")
        tests = _read_tree(path / "tests", tests=True)
        available_tests = {
            file.path for file in tests
            if PurePosixPath(file.path).name.startswith(("test_", "case_"))
        }
        allowed = manifest.get("allowed_test_files")
        if (
            not isinstance(allowed, list) or not allowed
            or any(not isinstance(name, str) or name not in available_tests for name in allowed)
            or len(set(allowed)) != len(allowed)
        ):
            raise ScenarioError("allowed_test_files must list distinct existing tests/test_*.py or tests/case_*.py files")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScenarioError(f"Cannot read scenario {path.name}: {exc}") from exc
    return Scenario(path.name, requirements, before, after, tests, frozenset(allowed))
