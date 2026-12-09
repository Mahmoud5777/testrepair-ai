"""Run a Maven or Gradle JUnit suite and turn its XML reports into the neutral run record
(the same ``PytestRun`` the Python adapter returns)."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from contracts.models import PytestSummary, TestFailure

from .pytest_runner import PytestRun

REPORT_DIRS = ("target/surefire-reports", "build/test-results/test")
MAX_REPORT_BYTES = 5_000_000
MAX_TRACE = 8000
ENV_NAMES = {
    "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
    # Toolchain locations only: provider credentials are never forwarded.
    "JAVA_HOME", "MAVEN_OPTS", "MAVEN_ARGS", "MAVEN_HOME", "M2_HOME", "GRADLE_USER_HOME",
    "GRADLE_OPTS", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
}
COMPILER_ERROR = re.compile(r"^\[ERROR\].*\.java.*$", re.MULTILINE)


def _environment() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() in ENV_NAMES}
    env.setdefault("LC_ALL", "C.UTF-8")
    return env


def build_arguments(tool: str, *, offline: bool = False) -> tuple[str, ...]:
    if tool == "maven":
        flags = ("-o",) if offline else ()
        return (*flags, "-B", "-ntp", "test")
    if tool == "gradle":
        flags = ("--offline", "-Porg.gradle.java.installations.auto-download=false") if offline else ()
        return (*flags, "--no-daemon", "--console=plain", "-q", "test")
    raise ValueError("Unsupported Java build tool.")


def build_command(workspace: Path) -> list[str]:
    override = os.environ.get("TESTREPAIR_JAVA_BUILD_CMD")
    if override:
        return shlex.split(override, posix=os.name != "nt")
    if (workspace / "pom.xml").is_file():
        tool = shutil.which("mvn")
        if tool is None:
            raise FileNotFoundError("Maven (mvn) is not installed or not on PATH")
        return [tool, *build_arguments("maven")]
    if any((workspace / name).is_file() for name in ("build.gradle", "build.gradle.kts")):
        tool = shutil.which("gradle")
        if tool is None:
            raise FileNotFoundError("Gradle is not installed or not on PATH")
        return [tool, *build_arguments("gradle")]
    raise FileNotFoundError("No pom.xml or build.gradle in the workspace")


def _clean(text: str, workspace: Path) -> str:
    for prefix in (str(workspace), workspace.as_posix()):
        text = text.replace(prefix, "<workspace>")
    return text


def _parse_report(path: Path, workspace: Path):
    if path.stat().st_size > MAX_REPORT_BYTES:
        raise ValueError(f"JUnit report too large: {path.name}")
    raw = path.read_bytes()
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError(f"Unsafe JUnit report: {path.name}")
    root = ET.fromstring(raw)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for case in suite.findall("testcase"):
            node = f"{case.get('classname', suite.get('name', ''))}#{case.get('name', '')}"
            problem, kind = case.find("failure"), "failed"
            if problem is None:
                problem, kind = case.find("error"), "errors"
            if problem is not None:
                body = (problem.text or "").strip()
                message = problem.get("message") or (body.splitlines() or [problem.get("type", "failure")])[0]
                yield node, kind, _clean(message, workspace), _clean(body, workspace)[:MAX_TRACE]
            elif case.find("skipped") is not None:
                yield node, "skipped", "", ""
            else:
                yield node, "passed", "", ""


def collect_reports(workspace: Path):
    counts = dict(passed=0, failed=0, errors=0, skipped=0)
    failures: list[TestFailure] = []
    collected: list[str] = []
    found = False
    for directory in REPORT_DIRS:
        root = workspace / directory
        if not root.is_dir():
            continue
        for path in sorted(root.glob("TEST-*.xml")):
            found = True
            for node, kind, message, trace in _parse_report(path, workspace):
                collected.append(node)
                counts[kind] += 1
                if kind in {"failed", "errors"}:
                    failures.append(TestFailure(node, "test", message, trace))
    if not found:
        return None, (), ()
    exit_code = 1 if failures else 0
    return PytestSummary(exit_code, **counts), tuple(failures), tuple(sorted(set(collected)))


def run_junit(workspace: Path, evidence: Path, timeout: float) -> PytestRun:
    evidence.mkdir(parents=True, exist_ok=True)
    for directory in REPORT_DIRS:
        shutil.rmtree(workspace / directory, ignore_errors=True)
    try:
        command = build_command(workspace)
    except FileNotFoundError as exc:
        return PytestRun(PytestSummary(None, 0, 0, 0, 0), (), str(exc))
    try:
        completed = subprocess.run(
            command, cwd=workspace, capture_output=True, timeout=timeout, env=_environment(),
        )
    except subprocess.TimeoutExpired as exc:
        (evidence / "stdout.txt").write_bytes(exc.stdout or b"")
        (evidence / "stderr.txt").write_bytes(exc.stderr or b"")
        return PytestRun(PytestSummary(None, 0, 0, 0, 0), (),
                         f"{Path(command[0]).name} exceeded {timeout:g} seconds", timed_out=True)
    (evidence / "stdout.txt").write_bytes(completed.stdout)
    (evidence / "stderr.txt").write_bytes(completed.stderr)
    output = completed.stdout.decode("utf-8", errors="replace")
    tool = Path(command[0]).name

    try:
        summary, failures, collected = collect_reports(workspace)
    except (ET.ParseError, ValueError, OSError) as exc:
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (), f"Invalid JUnit report: {exc}")
    if summary is None:
        errors = COMPILER_ERROR.findall(output)
        if completed.returncode and errors:  # compilation error = the Java "collection error"
            message = _clean(errors[0], workspace)[:300]
            failure = TestFailure("<compilation>", "collection", message,
                                  _clean("\n".join(errors), workspace)[:MAX_TRACE])
            return PytestRun(PytestSummary(2, 0, 0, 1, 0), (failure,))
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (),
                         f"{tool} exited with code {completed.returncode} without test reports")
    if completed.returncode and not failures:
        return PytestRun(PytestSummary(completed.returncode, summary.passed, 0, 0, summary.skipped), (),
                         f"The build failed after the tests (exit code {completed.returncode})",
                         collected=collected)
    return PytestRun(summary, failures, collected=collected)
