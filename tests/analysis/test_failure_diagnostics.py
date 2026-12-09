import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testrepair.ai.fake_provider import FakeProvider
from testrepair.ai.provider import ProviderError
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.persistence import AnalysisStore, CaseRecord


def write(project: Path, name: str, text: str) -> Path:
    target = project / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


@pytest.fixture
def target(tmp_path, monkeypatch):
    project = tmp_path / "Project for TestRepair"
    write(project, "pytest.ini", "[pytest]\ntestpaths = tests\n")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    return project


def record(store, project, *, cases=(), status="failed", error=None, **fields):
    analysis_id = store.create_analysis(project, framework="pytest", **fields)
    execution = store.record_execution(
        analysis_id, phase="head", framework="pytest", status=status, cases=cases, error=error,
    )
    return analysis_id, execution


@pytest.mark.parametrize("error_type", [
    "AssertionError", "TypeError", "AttributeError", "ImportError", "ModuleNotFoundError",
    "NameError", "ValueError", "KeyError", "IndexError",
])
def test_native_exception_types_are_individual_facts(target, tmp_path, error_type):
    case = CaseRecord(
        "test_value", "failed", error=f"{error_type}: fixture message",
        stack_trace=f"tests/test_value.py:12: {error_type}",
    )
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target, cases=[case])
        report = DiagnosticService(store).diagnose(analysis)
    diagnostic, = report["diagnostics"]
    assert diagnostic["error_type"] == error_type
    assert diagnostic["analysis_backend"] == "deterministic"
    assert diagnostic["git_correlation"]["status"] == "repository_unavailable"
    assert diagnostic["confidence"] == ("medium" if error_type in {"ImportError", "ModuleNotFoundError"} else "low")
    assert any(item["kind"] == "exception" for item in diagnostic["evidence"])


@pytest.mark.parametrize(("status", "issue", "kind"), [
    ("timeout", "timeout", "TIMEOUT"),
    ("environment_error", "incompatible_python", "PYTHON_COMPATIBILITY"),
    ("environment_error", "pytest_missing", "DEPENDENCY_ERROR"),
    ("environment_error", "pytest_error", "CONFIGURATION_ERROR"),
])
def test_execution_errors_do_not_invent_tests(target, tmp_path, status, issue, kind):
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target, status=status, error="Runner status",
                             options={"execution": {"error_kind": issue}})
        report = DiagnosticService(store).diagnose(analysis)
    diagnostic, = report["diagnostics"]
    assert diagnostic["error_type"] == kind
    assert diagnostic["test_name"] is None and report["failed_test_count"] == 0
    if status == "timeout":
        assert diagnostic["confidence"] == "high"


def test_collection_fixture_and_mock_remain_distinct(target, tmp_path):
    with AnalysisStore(tmp_path / "storage") as store:
        collection, _ = record(
            store, target,
            cases=[CaseRecord("tests/test_broken.py", "error",
                              stack_trace="tests/test_broken.py:2: SyntaxError", exception_type="SyntaxError")],
            options={"execution": {"error_kind": "collection_error", "collection_exit_code": 2}},
        )
        first, = DiagnosticService(store).diagnose(collection)["diagnostics"]
        assert first["phase"] == "collection" and "COLLECTION_ERROR" in first["categories"]
        mixed, _ = record(store, target, cases=[
            CaseRecord("test_fixture", "error", error="failed on setup with RuntimeError: fixture",
                       stack_trace="tests/conftest.py:7: RuntimeError"),
            CaseRecord("test_mock", "failed", error="AssertionError: Expected 'send' to be called once.",
                       stack_trace="tests/test_mock.py:5: AssertionError"),
        ])
        second, third = DiagnosticService(store).diagnose(mixed)["diagnostics"]
    assert second["deterministic"]["hypothesis"] == "fixture_failure"
    assert third["deterministic"]["hypothesis"] == "mock_expectation"
    assert second["diagnostic_id"] != third["diagnostic_id"]


@pytest.mark.parametrize(("message", "expected"), [
    ("Failed: DID NOT RAISE PurchaseLimitExceeded", "EXPECTED_EXCEPTION_NOT_RAISED"),
    ("shop.StockUnavailableError: empty stock", "CUSTOM_EXCEPTION"),
])
def test_distinguishes_missing_expected_exception_and_custom_exception(target, tmp_path, message, expected):
    write(target, "tests/test_shop.py", "def test_order(): pass\n")
    trace = f"tests/test_shop.py:1: in test_order\nE   {message}"
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target, cases=[CaseRecord("test_order", "failed", error=message, stack_trace=trace)])
        diagnosis, = DiagnosticService(store).diagnose(analysis)["diagnostics"]
    assert diagnosis["error_type"] == expected
    assert diagnosis["root_cause"] and diagnosis["scope"] == "uncertain"


def test_incomplete_trace_and_missing_source_preserve_uncertainty(target, tmp_path):
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target, cases=[
            CaseRecord("test_unknown", "failed", error="Incomplete test evidence"),
            CaseRecord("test_missing", "failed", error="TypeError: incompatible",
                       stack_trace="src/removed.py:22: TypeError"),
        ])
        unknown, missing = DiagnosticService(store).diagnose(analysis)["diagnostics"]
    assert unknown["error_type"] == "UNKNOWN" and unknown["root_cause"] is None
    assert unknown["confidence"] == "low" and unknown["affected_file"] is None
    assert missing["affected_file"] == "src/removed.py" and missing["affected_line"] == 22
    assert missing["confidence"] == "low"
    assert any(item["kind"] == "source_unavailable" for item in missing["evidence"])


def test_reads_junit_if_database_has_no_individual_rows(target, tmp_path):
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, execution = record(store, target)
        artifact = store.add_artifact(
            analysis, execution_id=execution, kind="junit_xml", filename="junit.xml",
            content=('<testsuite><testcase name="test_native" classname="tests.test_native" '
                     'time="0" file="tests/test_native.py"><failure message="ValueError: rejected">'
                     'tests/test_native.py:9: ValueError</failure></testcase></testsuite>'),
        )
        diagnostic, = DiagnosticService(store).diagnose(analysis)["diagnostics"]
    assert diagnostic["error_type"] == "ValueError"
    assert diagnostic["test_location"] == {"file": "tests/test_native.py", "line": 9}
    assert any(item["artifact_id"] == artifact for item in diagnostic["evidence"])


def test_junit_collector_dotted_name_matches_the_recorded_module_path(target, tmp_path):
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, execution = record(
            store, target, cases=[CaseRecord("tests/test_native.py", "error", exception_type="ModuleNotFoundError")],
            options={"execution": {"error_kind": "missing_dependency", "collection_exit_code": 2}},
        )
        store.add_artifact(
            analysis, execution_id=execution, kind="junit_xml", filename="collection.junit.xml",
            content=('<testsuite><testcase classname="" name="tests.test_native">'
                     '<error message="collection failure">tests/test_native.py:9: ModuleNotFoundError</error>'
                     '</testcase></testsuite>'),
        )
        diagnostic, = DiagnosticService(store).diagnose(analysis)["diagnostics"]
    assert diagnostic["error_type"] == "ModuleNotFoundError" and diagnostic["phase"] == "collection"
    assert any(item["kind"] == "junit" for item in diagnostic["evidence"])


def test_invalid_junit_keeps_saved_facts_and_does_not_read_outside_project(target, tmp_path):
    outside = write(tmp_path, "private.py", "OUTSIDE_MARKER = 98765\n")
    trace = f'  File "{outside}", line 1, in operation\nValueError: rejected'
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, execution = record(store, target, cases=[CaseRecord("test_portable", "failed", stack_trace=trace)])
        store.add_artifact(
            analysis, execution_id=execution, kind="junit_xml", filename="junit.xml", content="<bad",
        )
        report = DiagnosticService(store).diagnose(analysis)
    diagnostic, = report["diagnostics"]
    assert diagnostic["error_type"] == "ValueError"
    assert diagnostic["affected_file"] is None
    assert "OUTSIDE_MARKER" not in json.dumps(report)
    assert any("invalide" in message for message in report["warnings"])


def git(project, *args):
    return subprocess.check_output([
        "git", "-C", str(project), "-c", f"core.hooksPath={os.devnull}",
        "-c", "commit.gpgsign=false", *args,
    ], stderr=subprocess.PIPE, text=True, timeout=12).strip()


def snapshot(project):
    return {
        file.relative_to(project).as_posix(): (file.stat().st_mtime_ns, file.read_bytes())
        for file in project.rglob("*") if file.is_file()
    }


@pytest.mark.parametrize(("modified", "correlation"), [
    ("calc.py", "possible_link"), ("unrelated.py", "no_obvious_link"),
])
def test_git_correlation_uses_paths_and_line_ranges(target, tmp_path, modified, correlation):
    write(target, "calc.py", "def total(x):\n    return x + 1\n")
    write(target, "tests/test_calc.py", "from calc import total\n\ndef test_value(): assert total(2) == 3\n")
    git(target, "init", "-q", "-b", "main")
    git(target, "config", "user.name", "TestRepair Fixture")
    git(target, "config", "user.email", "testrepair@example.test")
    git(target, "config", "core.autocrlf", "false")
    git(target, "add", ".")
    git(target, "commit", "-qm", "base")
    base = git(target, "rev-parse", "HEAD")
    write(target, modified, "def total(x):\n    return x + '1'\n")
    git(target, "add", ".")
    git(target, "commit", "-qm", "change")
    head = git(target, "rev-parse", "HEAD")
    before = snapshot(target)
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target,
                             cases=[CaseRecord("test_value", "failed", error="TypeError: wrong operand",
                                               stack_trace="tests/test_calc.py:3:\ncalc.py:2: TypeError")],
                             base_ref=base, head_ref=head, working_tree_status="clean")
        diagnostic, = DiagnosticService(store).diagnose(analysis)["diagnostics"]
    git_result = diagnostic["git_correlation"]
    assert git_result["status"] == correlation
    assert git_result["base_ref"] == base and git_result["head_ref"] == head
    if correlation == "possible_link":
        assert git_result["matches"][0]["line_overlap"] is True
        assert "POTENTIAL_REGRESSION" in diagnostic["categories"]
    else:
        assert git_result["matches"] == []
    assert diagnostic["confidence"] == "medium"
    assert snapshot(target) == before


def test_ai_uses_only_anonymous_observations_and_caps_confidence(target, tmp_path, monkeypatch):
    confidential_value = "fixture-secret-value-unrelated-to-key-patterns"
    monkeypatch.setenv("PRIVATE_FIXTURE_TOKEN", confidential_value)
    write(target, ".env", "OTHER_SECRET=fixture-env-file-body\n")
    write(target, "calc.py", f"def total(x):\n    return x + {confidential_value!r}\n")
    provider = FakeProvider([{"decisions": [{
        "case": "d1", "hypothesis": "type_incompatibility", "evidence": ["e1"],
        "confidence": "high", "alternatives": ["invalid_input_or_api"],
    }]}])
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, execution = record(store, target, cases=[CaseRecord(
            "test_private_identifier", "failed",
            error=f"TypeError: {confidential_value}", stack_trace="calc.py:2: TypeError",
        )])
        store.add_artifact(analysis, execution_id=execution, kind="log", filename="stdout.txt",
                           content="fixture-stdout-not-for-provider")
        report = DiagnosticService(store, provider=provider).diagnose(analysis, backend="ai", ai_timeout=2)
        saved = store.get_analysis(analysis)
    diagnostic, = report["diagnostics"]
    assert diagnostic["analysis_backend"] == "ai" and diagnostic["confidence"] == "medium"
    assert diagnostic["ai"]["status"] == "accepted" and diagnostic["deterministic"]["hypothesis"] == "type_incompatibility"
    assert saved["llm_calls"][0]["status"] == "accepted"
    prompt, = provider.calls
    for value in (confidential_value, "fixture-env-file-body", ".env", str(target),
                  "test_private_identifier", "calc.py", "fixture-stdout-not-for-provider"):
        assert value not in prompt


def test_unverifiable_ai_citation_and_unavailable_provider_fall_back(target, tmp_path):
    provider = FakeProvider([{"decisions": [{
        "case": "d1", "hypothesis": "literal_expectation", "evidence": ["imaginary:file.py:400"],
        "confidence": "high", "alternatives": [],
    }]}])

    class Unavailable(FakeProvider):
        def generate(self, prompt, *, timeout=60):
            raise ProviderError("Provider failure contains a private token")

    case = CaseRecord("test_literal", "failed", error="AssertionError: assert 1 == 2",
                      stack_trace="tests/test_literal.py:1: AssertionError")
    write(target, "tests/test_literal.py", "def test_literal(): assert 1 == 2\n")
    with AnalysisStore(tmp_path / "storage") as store:
        analysis, _ = record(store, target, cases=[case])
        first = DiagnosticService(store, provider=provider).diagnose(analysis, backend="ai")
        second = DiagnosticService(store, provider=Unavailable()).diagnose(analysis, backend="ai")
        saved = store.get_analysis(analysis)
    first_d, = first["diagnostics"]
    second_d, = second["diagnostics"]
    assert first["advisor"]["status"] == "invalid_response" and second["advisor"]["status"] == "unavailable"
    assert first_d["analysis_backend"] == second_d["analysis_backend"] == "deterministic_fallback"
    assert first_d["diagnostic_id"] == second_d["diagnostic_id"]
    assert len(saved["failure_reports"]) == 1
    assert "imaginary:file.py" not in json.dumps(first)
    assert "private token" not in json.dumps(saved)


def test_cli_direct_diagnosis_is_saved_and_read_in_other_processes(target, tmp_path):
    write(target, "calc.py", "def total(x):\n    return x + '1'\n")
    write(target, "tests/test_behavior.py", """
from calc import total

def test_application():
    assert total(1) == 2

def test_assertion():
    assert 1 == 2
""")
    cli = [sys.executable, "-B", "-m", "testrepair.cli"]
    storage, results = tmp_path / "data", tmp_path / "exports"
    source = snapshot(target)
    result = subprocess.run(
        cli + ["run-project", str(target), "--python", sys.executable, "--diagnose",
               "--storage-dir", str(storage), "--results", str(results)],
        cwd=tmp_path, capture_output=True, timeout=40,
    )
    assert result.returncode == 1, result.stderr
    run = json.loads(result.stdout)
    analysis, report = run["analysis_id"], run["diagnostic_report"]
    assert report["failed_test_count"] == 2
    diagnoses = {item["test_name"]: item for item in report["diagnostics"]}
    assert diagnoses["test_application"]["affected_file"] == "calc.py"
    assert diagnoses["test_application"]["affected_line"] == 2 and diagnoses["test_application"]["scope"] == "application"
    assert diagnoses["test_assertion"]["scope"] == "test"
    for command, expected in (
        (["show", analysis], lambda data: data["failure_reports"] == [report]),
        (["report", "--analysis-id", analysis], lambda data: data == report),
        (["history", "--json"], lambda data: data[0]["failure_diagnostic_count"] == 2),
    ):
        response = subprocess.check_output(cli + command + ["--storage-dir", str(storage)], cwd=tmp_path, timeout=15)
        assert expected(json.loads(response))
    summary = subprocess.check_output(cli + ["summary", str(results), "--storage-dir", str(storage)],
                                      cwd=tmp_path, timeout=15)
    assert b"diagnostics=2" in summary
    assert snapshot(target) == source
