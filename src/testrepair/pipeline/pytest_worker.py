"""Collect pytest reports in the separate process that executes scenario code."""

import json
import sys
from pathlib import Path

import pytest


class Recorder:
    def __init__(self) -> None:
        self.counts = dict(passed=0, failed=0, errors=0, skipped=0)
        self.failures = []
        self.collected = []

    def pytest_collection_finish(self, session) -> None:
        self.collected = [item.nodeid for item in session.items]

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
    workspace = Path.cwd()
    config = workspace / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    sys.path.insert(0, str(workspace / "src"))
    sys.path.insert(0, str(workspace))
    recorder = Recorder()
    options = [
        "-c", str(config), f"--rootdir={workspace}", f"--confcutdir={workspace}",
        f"--basetemp={workspace / '.pytest-tmp'}", "-p", "no:cacheprovider",
        "-o", "python_files=test_*.py case_*.py", "--tb=short", "-q", "tests",
    ]
    if len(sys.argv) > 2:
        options.append(f"--junitxml={sys.argv[2]}")
    exit_code = int(pytest.main(options, plugins=[recorder]))
    report_path.write_text(
        json.dumps(dict(summary=dict(exit_code=exit_code, **recorder.counts),
                        failures=recorder.failures, collected=recorder.collected), ensure_ascii=False),
        encoding="utf-8",
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
