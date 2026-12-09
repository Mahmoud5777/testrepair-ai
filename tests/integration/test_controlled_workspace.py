"""Exercise controlled copies with independent fixture projects and real subprocesses."""

import json
import os
import shlex
import subprocess
import sys
import sysconfig
import venv
from pathlib import Path

import pytest

from testrepair.cli import main
from testrepair.pipeline.external_runner import ExternalTestRunner
from testrepair.pipeline import workspace as workspace_module


@pytest.fixture(autouse=True)
def stop_git_discovery_at_fixture_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")
    return path


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(root), "-c", "core.fsmonitor=false",
         "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false", *args],
        text=True, stderr=subprocess.PIPE, timeout=15,
    ).strip()


def content(root):
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*") if path.is_file()
    }


def python_project(root, body="def test_example(): assert True\n", *, filename="unusual folder/test_example.py"):
    write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["unusual folder"]\n')
    write(root, filename, body)


def run_python(root, tmp_path, **options):
    options.setdefault("python", Path(sys.executable))
    options.setdefault("timeout", 20)
    return ExternalTestRunner().run(root, results=tmp_path / "exports", workspace_mode="copy", **options)


@pytest.mark.parametrize("dirty", (False, True), ids=("clean", "dirty"))
def test_git_copy_uses_current_bytes_and_preserves_original(tmp_path, dirty):
    original = tmp_path / "Projet inconnu & Café"
    python_project(original, """
from pathlib import Path

def test_inputs_are_available_in_copy():
    assert Path.cwd().name == "workspace"
    assert not Path(".git").exists()
    assert Path("data/source.txt").read_text() == EXPECTED_DATA
    assert Path("models/sample.model").read_bytes() == bytes([0, 255, 3])
    assert Path("target/required.txt").read_text() == "required"
    assert Path("env/settings.yml").is_file()
    assert Path("generated/input.dat").is_file() == EXPECTED_UNTRACKED
    assert not Path(".pytest_cache").exists()
    Path("created-by-test.txt").write_text("workspace output")
""".replace("EXPECTED_DATA", repr("modified" if dirty else "initial"))
   .replace("EXPECTED_UNTRACKED", repr(dirty)))
    write(original, ".gitignore", ".pytest_cache/\nmodels/\n")
    write(original, "data/source.txt", "initial")
    write(original, "target/required.txt", "required")
    write(original, "env/settings.yml", "kept: true\n")
    write(original, "models/sample.model", b"\x00\xff\x03")
    write(original, ".pytest_cache/stale", "temporary")
    git(original, "init", "-q")
    git(original, "add", ".")
    git(original, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "initial")
    base = git(original, "rev-parse", "HEAD")
    write(original, "README.md", "Fixture documentation.")
    git(original, "add", "README.md")
    git(original, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "second")
    if dirty:
        write(original, "data/source.txt", "modified")
        write(original, "generated/input.dat", "untracked but necessary")
        write(original, "temporary.tmp", "user-excluded file")
    initial = content(original)
    before = git(original, "status", "--porcelain", "--untracked-files=all")

    result = run_python(original, tmp_path, keep_workspace=True, exclude=("*.tmp",))
    workspace = result["workspace"]
    copy = Path(workspace["path"])
    assert result["technical_status"] == "tests_passed", result
    assert result["project"]["path"] == workspace["original_path"] == str(original)
    assert copy != original and not copy.is_relative_to(original)
    assert workspace["cleanup_status"] == "retained" and workspace["created_at"]
    assert workspace["excluded_paths"][".git"] == "git_metadata"
    assert workspace["excluded_paths"][".pytest_cache"] == "cache"
    if dirty:
        assert workspace["excluded_paths"]["temporary.tmp"] == "configured"
        assert (copy / "generated/input.dat").is_file()
    assert (copy / "pyproject.toml").read_bytes() == (original / "pyproject.toml").read_bytes()
    assert (copy / "created-by-test.txt").read_text() == "workspace output"
    git_info = result["git"]
    assert git_info["base_ref"] == base and git_info["head_ref"] == git(original, "rev-parse", "HEAD")
    assert git_info["working_tree_status"] == ("dirty" if dirty else "clean")
    assert git_info["branch"] and git_info["repository_root"] == str(original)
    assert ("generated/input.dat" in git_info["untracked_files"]) == dirty
    assert any(item["path"] == "data/source.txt" for item in git_info["local_changes"]) == dirty
    assert content(original) == initial
    assert git(original, "status", "--porcelain", "--untracked-files=all") == before


@pytest.mark.parametrize(("config", "settings", "test_file"), [
    ("pytest.ini", "[pytest]\ntestpaths = specs\npython_files = verify_*.py\npythonpath = implementation\n",
     "specs/verify_runtime.py"),
    ("pyproject.toml", '[tool.pytest.ini_options]\ntestpaths=["verification"]\npythonpath=["implementation"]\n',
     "verification/test_runtime.py"),
])
def test_distinct_python_layouts_and_configuration_work_without_git(tmp_path, config, settings, test_file):
    root = tmp_path / "non git project"
    write(root, config, settings)
    write(root, "implementation/calc.py", "def answer(): return 21\n")
    write(root, test_file, """
from pathlib import Path
from calc import answer

def test_selected():
    assert answer() == 21
    assert Path.cwd().name == "workspace"

def test_not_selected():
    assert False
""")
    data = run_python(root, tmp_path, test_path=f"{test_file}::test_selected")
    assert data["technical_status"] == "tests_passed" and data["collected"] == 1
    assert data["workspace"]["repository_type"] == "non_git" and data["git"]["confidence_reduced"]
    assert data["workspace"]["cleanup_status"] == "removed"
    assert not Path(data["workspace"]["path"]).exists()
    assert (Path(data["result_path"]).parent / "junit.xml").is_file()


def test_uses_original_virtualenv_without_copying_or_modifying_it(tmp_path):
    root = tmp_path / "python app"
    python_project(root, """
import sys
from pathlib import Path

def test_environment():
    assert Path(sys.prefix).name == "local-runtime"
    assert not Path("local-runtime").exists()
""")
    environment = root / "local-runtime"
    venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(environment)
    exe = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = subprocess.check_output(
        [str(exe), "-I", "-B", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        text=True, timeout=12,
    ).strip()
    write(Path(site), "fixture-test-packages.pth", sysconfig.get_path("purelib") + "\n")
    original = content(root)
    data = run_python(root, tmp_path, python=None)
    assert data["technical_status"] == "tests_passed", data
    assert data["environment"]["source"] == "virtualenv"
    assert data["workspace"]["interpreter"] == str(exe)
    assert data["workspace"]["excluded_paths"]["local-runtime"] == "python_environment"
    assert content(root) == original


@pytest.mark.parametrize(("test_body", "status", "error"), [
    ("import missing_fixture_dependency_9da\n", "environment_error", "missing_dependency"),
    ("def test_cancel(): raise KeyboardInterrupt()\n", "cancelled", "cancelled"),
    ("import time\ndef test_slow(): time.sleep(30)\n", "timeout", "timeout"),
    ("def test_failure(): assert False\n", "tests_failed", None),
    ("# Empty pytest module.\n", "no_tests", "no_tests"),
])
def test_workspace_cleanup_after_successful_launch_with_various_outcomes(tmp_path, test_body, status, error):
    root = tmp_path / "fixture"
    python_project(root, test_body)
    original = content(root)
    result = run_python(root, tmp_path, timeout=6)
    assert (result["technical_status"], result["error_kind"]) == (status, error), result
    assert result["workspace"]["cleanup_status"] == "removed"
    assert not Path(result["workspace"]["path"]).exists()
    assert Path(result["result_path"]).is_file()
    assert content(root) == original


def test_run_and_diagnose_from_copy_persists_both_paths_after_restart(tmp_path):
    original = tmp_path / "outside project"
    python_project(original, "from logic import total\ndef test_total(): assert total(1) == 2\n")
    write(original, "logic.py", "def total(value):\n    return value + '2'\n")
    write(original, "pytest.ini", '[pytest]\ntestpaths = "unusual folder"\naddopts = --tb=native\n')
    storage = tmp_path / "history"
    exports = tmp_path / "reports"
    command = [sys.executable, "-B", "-m", "testrepair.cli"]
    response = subprocess.run(
        command + ["run-project", str(original), "--workspace", "copy", "--python", sys.executable,
                   "--diagnose", "--storage-dir", str(storage), "--results", str(exports)],
        cwd=tmp_path, capture_output=True, timeout=35,
    )
    assert response.returncode == 1, response.stderr
    run = json.loads(response.stdout)
    assert run["technical_status"] == "tests_failed"
    assert run["workspace"]["cleanup_status"] == "removed"
    assert run["diagnostic_report"]["workspace"] == run["workspace"]
    row, = run["diagnostic_report"]["diagnostics"]
    assert row["affected_file"] == "logic.py" and row["affected_line"] == 2
    old = json.loads(subprocess.check_output(
        command + ["show", run["analysis_id"], "--storage-dir", str(storage)], cwd=tmp_path, timeout=20,
    ))
    assert old["project"]["local_path"] == str(original)
    assert old["options"]["execution"]["workspace"] == run["workspace"]
    assert old["failure_reports"] == [run["diagnostic_report"]]


def test_cleanup_failure_is_reported_and_never_targets_origin(tmp_path, monkeypatch):
    original = tmp_path / "project"
    python_project(original, "from pathlib import Path\ndef test_output(): Path('generated').touch()\n")
    initial = content(original)
    rmtree = workspace_module.shutil.rmtree

    def pretend_locked(path, *args, **kwargs):
        if Path(path).name == "workspace":
            raise PermissionError("Fixture workspace locked")
        return rmtree(path, *args, **kwargs)

    monkeypatch.setattr(workspace_module.shutil, "rmtree", pretend_locked)
    run = run_python(original, tmp_path)
    assert run["technical_status"] == "tests_passed"
    assert run["workspace"]["cleanup_status"] == "cleanup_failed" and run["workspace"]["cleanup_error"]
    assert (Path(run["workspace"]["path"]) / "generated").is_file()
    assert content(original) == initial


def test_default_exclusions_can_be_disabled_and_absolute_patterns_are_rejected(tmp_path):
    root = tmp_path / "outside"
    python_project(root)
    write(root, ".pytest_cache/existing", "fixture")
    data = run_python(root, tmp_path, keep_workspace=True, default_excludes=False)
    assert (Path(data["workspace"]["path"]) / ".pytest_cache/existing").is_file()
    with pytest.raises(ValueError, match="relative"):
        run_python(root, tmp_path, exclude=("C:/data/*",))
    with pytest.raises(ValueError, match="--workspace copy"):
        ExternalTestRunner().run(root, keep_workspace=True)


def test_linked_input_requires_explicit_exclusion(tmp_path):
    root = tmp_path / "outside"
    python_project(root)
    outside = tmp_path / "other"
    write(outside, "dependency.bin", b"value")
    link = root / "linked resource"
    if os.name == "nt":
        response = subprocess.run(
            [os.environ["ComSpec"], "/d", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True, timeout=12,
        )
        if response.returncode != 0:
            pytest.skip("Junction creation unavailable on the test volume")
    else:
        link.symlink_to(outside, target_is_directory=True)
    failed = run_python(root, tmp_path, keep_workspace=True)
    assert failed["error_kind"] == "workspace_error" and "Exclude it explicitly" in failed["error"]
    assert failed["workspace"]["cleanup_status"] == "removed"
    accepted = run_python(root, tmp_path, exclude=("linked resource",), keep_workspace=True)
    assert accepted["technical_status"] == "tests_passed"
    assert accepted["workspace"]["excluded_paths"]["linked resource"] == "configured"
    assert not (Path(accepted["workspace"]["path"]) / "linked resource").exists()
    assert (outside / "dependency.bin").read_bytes() == b"value"


def write_builder(tmp_path, tool, body):
    name = "mvn" if tool == "maven" else "gradle"
    script = write(tmp_path, "tool code.py", body)
    binary = tmp_path / "installed tools"
    if os.name == "nt":
        write(binary, f"{name}.cmd", f'@echo off\n"{sys.executable}" -I -B "{script}" %*\nexit /b %errorlevel%\n')
    else:
        path = write(binary, name, f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -B {shlex.quote(str(script))} "$@"\n')
        path.chmod(0o755)
    jdk = tmp_path / "installed jdk"
    for exe in ("java", "javac"):
        path = write(jdk, f"bin/{exe}.exe" if os.name == "nt" else f"bin/{exe}", b"")
        path.chmod(0o755)
    write(jdk, "release", 'JAVA_VERSION="21.0.3"\n')
    return binary, jdk


@pytest.mark.parametrize(("tool", "descriptor", "offline"), [
    ("maven", "pom.xml", "-o"),
    ("gradle", "settings.gradle.kts", "--offline"),
])
def test_java_cli_runs_installed_builder_from_copy_and_persists_fresh_xml(
    tmp_path, monkeypatch, capsys, tool, descriptor, offline,
):
    project = tmp_path / "unknown java app"
    write(project, descriptor, "<project/>" if tool == "maven" else "// Fixture build descriptor.")
    write(project, "application/modules/cases/Keep.java", "class Keep {}")
    write(project, "data/fixtures.bin", b"fixture")
    stale = "old-reports/TEST-old.xml"
    write(project, stale, '<testsuite><testcase name="stale" /></testsuite>')
    binary, jdk = write_builder(tmp_path, tool, f"""
import os
import sys
from pathlib import Path

assert Path.cwd().name == "workspace"
assert Path({descriptor!r}).is_file()
assert Path("application/modules/cases/Keep.java").is_file()
assert Path("data/fixtures.bin").read_bytes() == b"fixture"
assert Path(os.environ["JAVA_HOME"]).name == "installed jdk"
assert {offline!r} in sys.argv
assert Path({stale!r}).is_file()
report = Path("child-module") / "custom-results" / "TEST-fixture.xml"
report.parent.mkdir(parents=True)
report.write_text('<testsuite><testcase classname="lab.Keep" name="observed" time="0.2">'
                  '<failure type="org.opentest4j.AssertionFailedError" message="expected">stack</failure>'
                  '</testcase></testsuite>', encoding="utf-8")
raise SystemExit(1)
""")
    monkeypatch.setenv("PATH", str(binary) + os.pathsep + os.environ["PATH"])
    initial = content(project)
    args = ["--storage-dir", str(tmp_path / "state")]
    code = main(["run-project", str(project), "--workspace", "copy", "--build-tool", tool,
                 "--java-home", str(jdk), "--diagnose", *args])
    captured = capsys.readouterr()
    assert code == 1, captured.err
    assert captured.out, captured.err
    run = json.loads(captured.out)
    assert run["technical_status"] == "tests_failed", run
    assert run["framework"] == "junit" and run["build_exit_code"] == 1
    assert run["workspace"]["build_tool"] == tool and run["environment"]["java_version"] == "21.0.3"
    assert run["collected"] == 1 and run["failed_tests"] == ["observed"]
    assert run["diagnostic_report"]["diagnostics"][0]["error_type"] == "AssertionError"
    assert content(project) == initial and not Path(run["workspace"]["path"]).exists()
    assert main(["show", run["analysis_id"], *args]) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["project"]["local_path"] == str(project)
    assert saved["test_executions"][0]["framework"] == "junit"
    assert saved["options"]["execution"]["workspace"] == run["workspace"]


def test_java_missing_build_dependencies_do_not_turn_old_reports_into_success(tmp_path, monkeypatch):
    project = tmp_path / "offline java"
    write(project, "pom.xml", "<project/>")
    write(project, "previous/TEST-stale.xml", '<testsuite><testcase name="old" /></testsuite>')
    binary, jdk = write_builder(
        tmp_path, "maven", 'print("Missing dependency in offline repository")\nraise SystemExit(1)\n',
    )
    monkeypatch.setenv("PATH", str(binary) + os.pathsep + os.environ["PATH"])
    run = ExternalTestRunner().run(project, workspace_mode="copy", java_home=jdk, results=tmp_path / "exports")
    assert run["technical_status"] == "environment_error" and run["error_kind"] == "dependency_resolution"
    assert run["total"] == 0 and "junit.xml" not in run["artifacts"]
    assert run["workspace"]["cleanup_status"] == "removed"
