"""Run pytest with a deadline and collect structured evidence."""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from contracts.models import PytestSummary, TestFailure


@dataclass(frozen=True)
class PytestRun:
    summary: PytestSummary
    failures: tuple[TestFailure, ...]
    error: str | None = None
    timed_out: bool = False
    collected: tuple[str, ...] = ()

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


def run_pytest(workspace: Path, evidence: Path, timeout: float) -> PytestRun:
    evidence.mkdir(parents=True, exist_ok=True)
    report = evidence.resolve() / "pytest.json"
    report.unlink(missing_ok=True)
    worker = Path(__file__).with_name("pytest_worker.py").resolve()
    try:
        completed = subprocess.run(
            [sys.executable, str(worker), str(report)],
            cwd=workspace, capture_output=True, timeout=timeout,
            env=_worker_environment(),
        )
    except subprocess.TimeoutExpired as exc:
        (evidence / "stdout.txt").write_bytes(exc.stdout or b"")
        (evidence / "stderr.txt").write_bytes(exc.stderr or b"")
        return PytestRun(PytestSummary(None, 0, 0, 0, 0), (),
                         f"pytest exceeded {timeout:g} seconds", timed_out=True)

    (evidence / "stdout.txt").write_bytes(completed.stdout)
    (evidence / "stderr.txt").write_bytes(completed.stderr)
    if not report.is_file():
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (),
                         "pytest exited without a structured report")
    try:
        payload = json.loads(report.read_text(encoding="utf-8"))
        summary = PytestSummary(**payload["summary"])
        failures = tuple(TestFailure(**failure) for failure in payload["failures"])
        collected = tuple(payload["collected"])
        if any(not isinstance(node, str) for node in collected):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return PytestRun(PytestSummary(completed.returncode, 0, 0, 0, 0), (),
                         "pytest produced an invalid structured report")
    is_test_failure = summary.exit_code in (1, 2) and bool(failures)
    error = None
    if not (summary.exit_code == completed.returncode == 0 and summary.passed > 0 or
            summary.exit_code == completed.returncode and is_test_failure):
        error = f"pytest stopped with exit code {completed.returncode}"
    return PytestRun(summary, failures, error, collected=collected)
