"""Run pytest with a deadline and collect structured evidence."""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from contracts.models import PytestSummary, TestFailure

from .result_writer import write_text

@dataclass(frozen=True)
class PytestRun:
    summary: PytestSummary
    failures: tuple[TestFailure, ...]
    error: str | None = None
    timed_out: bool = False
    collected: tuple[str, ...] = ()
    duration_seconds: float | None = None
    command: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.error is None and self.summary.exit_code == 0 and self.summary.passed > 0


def _worker_environment() -> dict[str, str]:
    # The worker needs interpreter/system settings, never provider credentials.
    names = {
        "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP",
        "TMPDIR", "LANG", "LC_ALL",
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in names}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    return env


def run_pytest(workspace: Path, evidence: Path, timeout: float, *, junit_xml: bool = False) -> PytestRun:
    evidence.mkdir(parents=True, exist_ok=True)
    report = evidence.resolve() / "pytest.json"
    report.unlink(missing_ok=True)
    worker = Path(__file__).with_name("pytest_worker.py").resolve()
    if junit_xml:
        (evidence / "junit.xml").unlink(missing_ok=True)
    with TemporaryDirectory(prefix="testrepair-pytest-") as scratch:
        raw_report = Path(scratch) / "pytest.json"
        raw_xml = Path(scratch) / "junit.xml"
        command = (sys.executable, str(worker), str(raw_report))
        if junit_xml:
            command += (str(raw_xml),)
        started = perf_counter()
        try:
            completed = subprocess.run(
                command, cwd=workspace, capture_output=True, timeout=timeout, env=_worker_environment(),
            )
        except subprocess.TimeoutExpired as exc:
            duration = perf_counter() - started
            _write_output(evidence, exc.stdout, exc.stderr)
            return PytestRun(
                PytestSummary(None, 0, 0, 0, 0), (), f"pytest exceeded {timeout:g} seconds",
                timed_out=True, duration_seconds=duration, command=command,
            )
        duration = perf_counter() - started
        _write_output(evidence, completed.stdout, completed.stderr)
        for raw in (raw_report, raw_xml):
            if raw.is_file():
                write_text(evidence / raw.name, raw.read_text(encoding="utf-8"))

    metrics = {"duration_seconds": duration, "command": command}
    if not report.is_file():
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (),
                         "pytest exited without a structured report", **metrics)
    try:
        payload = json.loads(report.read_text(encoding="utf-8"))
        summary = PytestSummary(**payload["summary"])
        failures = tuple(TestFailure(**failure) for failure in payload["failures"])
        collected = tuple(payload["collected"])
        if any(not isinstance(node, str) for node in collected):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (),
                         "pytest produced an invalid structured report", **metrics)
    is_test_failure = summary.exit_code in (1, 2) and bool(failures)
    error = None
    if not (summary.exit_code == completed.returncode == 0 and summary.passed > 0 or
            summary.exit_code == completed.returncode and is_test_failure):
        error = f"pytest stopped with exit code {completed.returncode}"
    return PytestRun(summary, failures, error, collected=collected, **metrics)


def _write_output(evidence: Path, stdout: bytes | None, stderr: bytes | None) -> None:
    for name, content in (("stdout.txt", stdout), ("stderr.txt", stderr)):
        write_text(evidence / name, (content or b"").decode("utf-8", errors="replace"))
