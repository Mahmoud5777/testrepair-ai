import json
import os
import subprocess
import sys
import venv
from pathlib import Path
from xml.etree import ElementTree

import pytest

from testrepair.cli import main
from testrepair.pipeline import project_python
from testrepair.pipeline.external_runner import ExternalTestRunner


def write(root: Path, relative: str, text: str) -> Path:
    file = root / relative
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    return file


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "Projet externe & Café"
    write(root, "pytest.ini", "[pytest]\ntestpaths = tests\n")
    # The Windows temporary directory may itself live in an ancestor Git repository.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    return root


def run(project: Path, tmp_path: Path, **options) -> dict:
    options.setdefault("python", Path(sys.executable))
    options.setdefault("results", tmp_path / "results")
    options.setdefault("timeout", 20)
    return ExternalTestRunner().run(project, **options)


def make_venv(project: Path, *, with_pytest: bool) -> Path:
    directory = project / ".venv"
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(directory)
    executable = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if with_pytest:
        purelib = subprocess.check_output([
            str(executable), "-I", "-B", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))",
        ], text=True, timeout=10).strip()
        # The fixture supplies the already installed test packages to its environment.
        (Path(purelib) / "fixture-test-packages.pth").write_text(
            str(Path(pytest.__file__).resolve().parent.parent) + "\n", encoding="utf-8",
        )
    return executable


def snapshot(root: Path) -> dict:
    return {
        file.relative_to(root).as_posix(): (file.stat().st_mtime_ns, file.read_bytes()) if file.is_file() else None
        for file in root.rglob("*")
    }


def git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *arguments],
        stderr=subprocess.PIPE, text=True, timeout=10,
    ).strip()


def test_cli_real_pytest_persists_results_preserves_git_and_reopens_history(project, tmp_path, monkeypatch):
    secret = "fixture-secret-value-12c83d"
    monkeypatch.setenv("GITHUB_TOKEN", secret)
    monkeypatch.setenv("PYTEST_ADDOPTS", "--deliberately-unsupported-option")
    write(project, "module_under_test.py", "value = 42\n")
    write(project, "pytest.ini", """[pytest]
testpaths = tests
addopts = -s --log-file=unexpected.log --junitxml=unexpected.xml
""")
    write(project, "tests/test_live.py", f"""
import os
from pathlib import Path
import pytest
import module_under_test

def test_first():
    assert Path.cwd() == Path(__file__).resolve().parents[1]
    assert module_under_test.value == 42
    assert "GITHUB_TOKEN" not in os.environ
    print({secret!r})

def test_second():
    assert 1 + 1 == 2

def test_failed():
    assert False, "expected fixture failure"

@pytest.mark.skip(reason="fixture skip")
def test_skipped():
    raise AssertionError()

@pytest.fixture
def broken():
    raise RuntimeError("expected setup error")

def test_error(broken):
    pass
""")
    git(project, "init", "-q", "-b", "main")
    git(project, "config", "user.name", "TestRepair Fixture")
    git(project, "config", "user.email", "testrepair@example.test")
    git(project, "add", ".")
    git(project, "commit", "-qm", "fixture")
    head = git(project, "rev-parse", "HEAD")
    write(project, "untracked.txt", "local data\n")
    before = snapshot(project)
    storage = tmp_path / "sqlite store"
    results = tmp_path / "external results"
    cli = [sys.executable, "-B", "-m", "testrepair.cli"]

    completed = subprocess.run(
        cli + ["run-project", str(project), "--python", sys.executable, "--persist",
               "--storage-dir", str(storage), "--results", str(results), "--pytest-timeout", "30"],
        cwd=tmp_path, capture_output=True, timeout=45,
    )
    assert completed.returncode == 1, completed.stderr
    data = json.loads(completed.stdout)
    assert data["technical_status"] == "tests_failed"
    assert data["project"]["test_framework"] == "pytest"
    assert (data["collected"], data["total"], data["passed"], data["failed"], data["skipped"], data["errors"]) == (5, 5, 2, 1, 1, 1)
    assert (data["collection_exit_code"], data["pytest_exit_code"]) == (0, 1)
    assert data["environment"]["python_version"] and data["environment"]["pytest_version"]
    assert data["environment"]["source"] == "explicit"
    assert "--collect-only" in data["collection"]["command"]
    assert any(flag.startswith("--junitxml=") for flag in data["execution"]["command"])
    assert set(data["failed_tests"]) == {"test_failed", "test_error"}
    assert all(case["stack_trace"] for case in data["test_cases"] if case["status"] in {"error", "failed"})
    assert snapshot(project) == before

    artifact_dir = Path(data["result_path"]).parent
    assert artifact_dir.is_relative_to(results)
    assert {"result.json", "environment.json", "junit.xml", "stdout.txt", "stderr.txt"} <= {
        path.name for path in artifact_dir.iterdir()
    }
    assert ElementTree.parse(artifact_dir / "junit.xml").getroot().tag == "testsuites"
    assert "[REDACTED]" in (artifact_dir / "stdout.txt").read_text(encoding="utf-8")
    assert secret.encode() not in completed.stdout
    assert all(secret.encode() not in path.read_bytes() for path in artifact_dir.iterdir())
    assert secret.encode() not in (storage / "testrepair.db").read_bytes()

    history = json.loads(subprocess.check_output(
        cli + ["history", "--json", "--storage-dir", str(storage)], cwd=tmp_path, timeout=15,
    ))
    row, = history
    assert row["id"] == data["analysis_id"]
    saved = json.loads(subprocess.check_output(
        cli + ["show", row["id"], "--storage-dir", str(storage)], cwd=tmp_path, timeout=15,
    ))
    assert (saved["head_ref"], saved["working_tree_status"]) == (head, "dirty")
    assert saved["options"]["execution"]["collected"] == 5
    assert saved["test_executions"][0]["phase"] == "head"
    assert len(saved["test_executions"][0]["test_cases"]) == 5
    assert any(a["filename"] == "junit.xml" and (storage / a["relative_path"]).exists() for a in saved["artifacts"])
    summary = subprocess.check_output(cli + ["summary", str(results)], cwd=tmp_path, timeout=15)
    assert b"collected=5" in summary and b"failed=1" in summary


def test_selects_target_virtualenv_and_runs_a_specific_node(project, tmp_path):
    executable = make_venv(project, with_pytest=True)
    write(project, "tests/test avec espaces.py", """
import os
import sys
from pathlib import Path

def test_selected():
    assert Path(sys.prefix).name == ".venv"
    assert Path(os.environ["VIRTUAL_ENV"]) == Path(sys.prefix)

def test_not_selected():
    assert False
""")
    data = run(project, tmp_path, python=None, test_path="tests/test avec espaces.py::test_selected")
    assert data["environment"]["source"] == "virtualenv"
    assert data["environment"]["interpreter"] == str(executable)
    assert data["technical_status"] == "tests_passed"
    assert data["collected"] == data["passed"] == 1


def test_missing_pytest_in_target_venv_reports_environment_error(project, tmp_path):
    executable = make_venv(project, with_pytest=False)
    write(project, "tests/test_simple.py", "def test_it(): assert True\n")
    data = run(project, tmp_path, python=None)
    assert data["technical_status"] == "environment_error" and data["error_kind"] == "pytest_missing"
    assert data["environment"]["interpreter"] == str(executable)
    assert data["environment"]["pytest_version"] is None
    assert data["execution"] is None and data["collection"] is None
    assert data["pytest_exit_code"] is None


def test_system_interpreter_is_used_when_no_target_environment_exists(project, tmp_path, monkeypatch):
    write(project, "tests/test_simple.py", "def test_it(): assert True\n")
    # Supply a known usable interpreter to the system search on hosts with an isolated test harness.
    monkeypatch.setattr(project_python, "_system_interpreters", lambda *_: [Path(sys.executable)])
    data = run(project, tmp_path, python=None)
    assert data["environment"]["source"] == "system"
    assert data["technical_status"] == "tests_passed" and data["passed"] == 1
    assert data["analysis_id"] is None


def test_system_discovery_checks_versioned_executables(project, tmp_path, monkeypatch):
    suffix = ".exe" if os.name == "nt" else ""
    system = write(tmp_path, f"system/python3.11{suffix}", "")
    system.chmod(0o700)
    monkeypatch.setenv("PATH", str(system.parent))
    monkeypatch.setattr(sys, "_base_executable", str(tmp_path / "unavailable"))
    assert project_python._system_interpreters(project, None) == [system]


@pytest.mark.parametrize(("source", "status", "issue"), [
    ("def test_broken(:\n", "collection_error", "collection_error"),
    ("import testrepair_fixture_missing_package_55cd\n", "environment_error", "missing_dependency"),
    ("raise ImportError('fixture import exception')\n", "environment_error", "import_error"),
])
def test_structured_collection_and_import_errors(project, tmp_path, source, status, issue):
    write(project, "tests/test_broken.py", source)
    data = run(project, tmp_path)
    assert (data["technical_status"], data["error_kind"]) == (status, issue)
    assert data["execution"] is None and data["collection_exit_code"] == 2
    case, = data["test_cases"]
    assert case["status"] == "error" and case["stack_trace"]


def test_no_tests_is_reported_without_running_suite(project, tmp_path):
    (project / "tests").mkdir()
    data = run(project, tmp_path)
    assert data["technical_status"] == "no_tests" and data["collected"] == 0
    assert data["collection_exit_code"] == 5 and data["execution"] is None


def test_timeout_is_captured_and_keeps_structured_result(project, tmp_path):
    write(project, "tests/test_wait.py", "import time\n\ndef test_wait(): time.sleep(30)\n")
    data = run(project, tmp_path, timeout=5)
    assert data["technical_status"] == "timeout"
    assert data["collected"] == 1
    assert data["execution"]["stop_reason"] == "timeout"
    assert data["pytest_exit_code"] is None and Path(data["result_path"]).is_file()


def test_pytest_interruption_produces_cancellation(project, tmp_path):
    write(project, "tests/test_interrupt.py", "def test_interrupt(): raise KeyboardInterrupt()\n")
    data = run(project, tmp_path)
    assert data["technical_status"] == "cancelled" and data["pytest_exit_code"] == 2


@pytest.mark.parametrize(("operation", "issue"), [
    ("report.unlink()", "missing_junit_xml"),
    ("report.write_text('<bad', encoding='utf-8')", "invalid_junit_xml"),
])
def test_missing_or_invalid_junit_is_distinct_from_pytest_exit_code(project, tmp_path, operation, issue):
    write(project, "tests/test_report.py", "def test_valid(): assert True\n")
    write(project, "conftest.py", f"""
from pathlib import Path

def pytest_unconfigure(config):
    if not config.getoption("collectonly"):
        report = Path(config.getoption("xmlpath"))
        {operation}
""")
    data = run(project, tmp_path)
    assert data["technical_status"] == "report_error" and data["error_kind"] == issue
    assert data["collected"] == 1 and data["pytest_exit_code"] == 0
    assert "junit.xml" not in data["artifacts"]


def test_invalid_test_path_and_internal_artifacts_are_rejected(project, tmp_path, capsys):
    write(tmp_path, "outside.py", "def test_outside(): assert True\n")
    args = ["run-project", str(project), "--python", sys.executable]
    assert main(args + ["--test-path", "../outside.py", "--results", str(tmp_path / "results")]) == 1
    assert "inside the project" in capsys.readouterr().err
    assert main(args + ["--results", str(project / "results")]) == 1
    assert "outside the inspected project" in capsys.readouterr().err
    assert not (project / "results").exists()
