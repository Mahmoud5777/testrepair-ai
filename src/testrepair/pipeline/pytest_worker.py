"""Collect pytest reports in the separate process that executes scenario code."""

import json
import os
import sys
from pathlib import Path

import pytest


class Recorder:
    def __init__(self) -> None:
        self.counts = dict(passed=0, failed=0, errors=0, skipped=0)
        self.failures = []

    def _record_failure(self, report, phase: str) -> None:
        crash = getattr(report.longrepr, "reprcrash", None)
        traceback = report.longreprtext
        message = str(crash.message) if crash else traceback
        for prefix in (str(Path.cwd()), Path.cwd().as_posix()):
            message = message.replace(prefix, "<workspace>")
            traceback = traceback.replace(prefix, "<workspace>")
        self.failures.append(
            dict(nodeid=report.nodeid, phase=phase, message=message, traceback=traceback)
        )

    def pytest_collectreport(self, report) -> None:
        if report.failed:
            self.counts["errors"] += 1
            self._record_failure(report, "collection")

    def pytest_runtest_logreport(self, report) -> None:
        if report.failed:
            self.counts["failed" if report.when == "call" else "errors"] += 1
            self._record_failure(report, "test")
        elif report.skipped:
            self.counts["skipped"] += 1
        elif report.when == "call":
            self.counts["passed"] += 1


def main() -> int:
    report_path = Path(sys.argv[1])
    sys.path.insert(0, str(Path.cwd()))
    recorder = Recorder()
    exit_code = int(pytest.main(
        ["-c", os.devnull, "-p", "no:cacheprovider", "--tb=short", "-q", "tests"],
        plugins=[recorder],
    ))
    report_path.write_text(
        json.dumps(dict(summary=dict(exit_code=exit_code, **recorder.counts),
                        failures=recorder.failures), ensure_ascii=False),
        encoding="utf-8",
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
