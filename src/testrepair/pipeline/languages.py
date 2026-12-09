"""Language adapters: everything the pipeline needs to know about a test ecosystem.

Diagnosis, patch application and evaluation are language-neutral. A
``TestLanguage`` supplies the few things that are not: which files may be
edited, how the suite is executed, and how "the assertions are preserved" is
checked on a proposed test edit.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from pathlib import Path, PurePosixPath
from typing import Any


class TestLanguage(ABC):
    __test__ = False  # not a pytest test class

    name: str
    display: str
    source_suffix: str
    test_root: str          # public prefix of every test file
    test_dir_hint: str      # shown in manifest validation errors
    extra_source_files: frozenset[str] = frozenset()
    _source_path: re.Pattern

    def valid_source_path(self, relative: str) -> bool:
        return relative in self.extra_source_files or bool(self._source_path.fullmatch(relative))

    def valid_test_path(self, public: str) -> bool:
        return public.startswith(self.test_root) and bool(self._source_path.fullmatch(public))

    def public_test_path(self, relative: str) -> str:
        return f"{self.test_root}{relative}"

    def is_test_file(self, public: str) -> bool:
        return self.valid_test_path(public) and self._is_test_name(PurePosixPath(public).name)

    def forbidden_source_path(self, relative: str) -> str | None:
        return None

    @abstractmethod
    def _is_test_name(self, name: str) -> bool: ...

    @abstractmethod
    def run_tests(self, workspace: Path, evidence: Path, timeout: float) -> Any:
        """Run the suite and return the neutral run record (``PytestRun``)."""

    @abstractmethod
    def prepare_checks(self, workspace: Path) -> Any:
        """Collect the names a patched test may legitimately refer to."""

    @abstractmethod
    def check_edit(self, old: str, new: str, context: Any) -> None:
        """Raise ``PatchError`` when a test edit weakens or removes checks."""

    def environment(self) -> dict[str, str]:
        return {}


class PythonLanguage(TestLanguage):
    name = "python"
    display = "Python"
    source_suffix = ".py"
    test_root = "tests/"
    test_dir_hint = "tests/test_*.py or tests/case_*.py"
    _source_path = re.compile(r"(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.py")

    def _is_test_name(self, name: str) -> bool:
        return name.startswith(("test_", "case_"))

    def forbidden_source_path(self, relative: str) -> str | None:
        if PurePosixPath(relative).parts[0] == "tests":
            return "Source snapshots cannot put files under tests/"
        return None

    def run_tests(self, workspace: Path, evidence: Path, timeout: float):
        from .pytest_runner import run_pytest
        return run_pytest(workspace, evidence, timeout)

    def prepare_checks(self, workspace: Path):
        from .patch_guard import _source_names
        return _source_names(workspace)

    def check_edit(self, old: str, new: str, context) -> None:
        from .patch_guard import _check_edit
        modules, symbols = context
        _check_edit(old, new, modules, symbols)

    def environment(self) -> dict[str, str]:
        import sys
        from importlib.metadata import version
        return {"python": sys.version.split()[0], "pytest": version("pytest")}


class JavaLanguage(TestLanguage):
    """Maven or Gradle projects tested with JUnit 5 (Spring Boot tests included)."""

    name = "java"
    display = "Java"
    source_suffix = ".java"
    test_root = "src/test/java/"
    test_dir_hint = "src/test/java/**/*Test.java"
    extra_source_files = frozenset({
        "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts",
    })
    _source_path = re.compile(r"(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.java")

    def _is_test_name(self, name: str) -> bool:
        return name.endswith(("Test.java", "Tests.java"))

    def forbidden_source_path(self, relative: str) -> str | None:
        if relative.startswith("src/test/"):
            return "Source snapshots cannot put files under src/test/"
        return None

    def run_tests(self, workspace: Path, evidence: Path, timeout: float):
        import os

        from .junit_runner import run_junit
        # A JVM build (and a Spring context) is slower than pytest: never go below the Java floor.
        floor = float(os.environ.get("TESTREPAIR_JAVA_TIMEOUT", "600"))
        return run_junit(workspace, evidence, max(timeout, floor))

    def prepare_checks(self, workspace: Path):
        from .java_guard import source_symbols
        return source_symbols(workspace)

    def check_edit(self, old: str, new: str, context) -> None:
        from .java_guard import check_edit
        check_edit(old, new, context)

    def environment(self) -> dict[str, str]:
        import shutil
        import subprocess
        info = {}
        for tool, flag in (("java", "-version"), ("mvn", "-v"), ("gradle", "-v")):
            path = shutil.which(tool)
            if not path:
                continue
            try:
                out = subprocess.run([path, flag], capture_output=True, text=True, timeout=20)
                info[tool] = ((out.stdout or out.stderr).strip().splitlines() or [""])[0]
            except (OSError, subprocess.SubprocessError):
                info[tool] = "unavailable"
        return info


PYTHON = PythonLanguage()
JAVA = JavaLanguage()
LANGUAGES: dict[str, TestLanguage] = {PYTHON.name: PYTHON, JAVA.name: JAVA}


def get_language(name: str | None) -> TestLanguage:
    key = "python" if name is None else name
    try:
        return LANGUAGES[key]
    except (KeyError, TypeError):
        raise ValueError(f"Unsupported scenario language: {name!r}") from None
