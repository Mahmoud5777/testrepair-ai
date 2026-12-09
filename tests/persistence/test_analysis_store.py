import hashlib
import io
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest

from testrepair.ai import real_provider
from testrepair.cli import main
from testrepair.persistence import AnalysisNotFound, AnalysisStore, CaseRecord

REPO = Path(__file__).resolve().parents[2]


def test_real_pytest_history_survives_separate_cli_processes(tmp_path, monkeypatch):
    storage = tmp_path / "historique local"
    results = tmp_path / "resultats du benchmark"
    monkeypatch.setenv("TESTREPAIR_STORAGE_DIR", str(storage))
    cli = [sys.executable, "-m", "testrepair.cli"]
    subprocess.run(
        cli + ["run", "S01", "--persist", "--max-attempts", "1", "--results", str(results)],
        cwd=REPO, capture_output=True, check=True, timeout=90,
    )

    listed, = json.loads(subprocess.check_output(cli + ["history", "--json"], cwd=tmp_path, timeout=30))
    analysis_id = listed["id"]
    assert (results / analysis_id / "result.json").is_file()
    data = json.loads(subprocess.check_output(
        cli + ["show", analysis_id, "--storage-dir", str(storage)], cwd=tmp_path, timeout=30,
    ))
    assert (data["origin"], data["status"], data["summary"]) == ("benchmark", "completed", "tests_passed")
    assert data["project"]["name"] == "S01"
    assert data["finished_at"] is not None
    base, head, validation = data["test_executions"]
    assert [(row["phase"], row["status"]) for row in (base, head, validation)] == [
        ("base", "passed"), ("head", "failed"), ("validation", "passed"),
    ]
    assert len({base["id"], head["id"], validation["id"]}) == 3
    failed, = [case for case in head["test_cases"] if case["status"] == "failed"]
    assert failed["name"] and failed["duration_seconds"] >= 0
    assert failed["error"] and failed["stack_trace"]
    assert all(case["status"] == "passed" for case in validation["test_cases"])
    assert {row["execution_id"] for row in data["artifacts"] if row["kind"] == "junit_xml"} == {
        base["id"], head["id"], validation["id"],
    }
    assert {"report", "junit_xml", "log", "patch"} <= {row["kind"] for row in data["artifacts"]}
    for artifact in data["artifacts"]:
        content = (storage / artifact["relative_path"]).read_bytes()
        assert (len(content), hashlib.sha256(content).hexdigest()) == (artifact["size_bytes"], artifact["sha256"])
    assert data["diagnoses"][0]["method"] == "simulated"
    assert data["diagnoses"][0]["evidence"]
    assert data["llm_calls"] == []
    assert data["validations"][0]["execution_id"] == validation["id"]
    assert data["patches"][0]["id"] == data["validations"][0]["patch_id"]


def test_crud_and_artifact_cleanup_leave_other_history(tmp_path):
    source = tmp_path / "Projet"
    source.mkdir()
    storage = tmp_path / "data"
    with AnalysisStore(storage) as store:
        first = store.create_analysis(source, base_ref="main~1")
        second = store.create_analysis(source, head_ref="main")
        assert first != second
        store.update_analysis(first, status="running")
        execution_id = store.record_execution(
            first, phase="validation", framework="pytest", status="passed",
            cases=[CaseRecord("test_ok", "passed", 0.1)],
        )
        artifact_id = store.add_artifact(first, filename="change.diff", kind="patch", content="diff de test")
        patch_id = store.record_patch(first, artifact_id=artifact_id, patch_type="source_patch", files=["app.py"])
        store.record_validation(first, patch_id=patch_id, status="passed", execution_id=execution_id)
        store.record_diagnosis(first, category="bug_probable", summary="Comportement en régression")
        store.record_llm_call(first, task="diagnosis", provider="gemini", model="fixture-model", status="completed")
        store.update_analysis(first, status="completed", summary="Réparation vérifiée")
    source.rename(tmp_path / "Projet déplacé")

    with AnalysisStore(storage) as store:
        loaded = store.get_analysis(first)
        assert loaded["base_ref"] == "main~1"
        assert loaded["summary"] == "Réparation vérifiée"
        assert loaded["started_at"] <= loaded["finished_at"]
        assert store.get_analysis(second)["project"]["id"] == loaded["project"]["id"]
        assert store.history(limit=1)[0]["id"] == second
        assert store.delete_analysis(first)
        assert not store.delete_analysis(first)
        assert not (storage / "artifacts" / first).exists()
        with pytest.raises(AnalysisNotFound):
            store.get_analysis(first)
        assert store.get_analysis(second)["head_ref"] == "main"

    connection = sqlite3.connect(storage / "testrepair.db")
    try:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        for table in ("test_executions", "test_case_results", "diagnoses", "llm_calls", "artifacts", "patches", "validations"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM alembic_version").fetchone() == (1,)
    finally:
        connection.close()


def test_execution_rollback_and_analysis_ownership(tmp_path):
    with AnalysisStore(tmp_path / "store") as store:
        first = store.create_analysis(tmp_path)
        second = store.create_analysis(tmp_path)
        with pytest.raises(ValueError, match="test case"):
            store.record_execution(
                first, phase="head", framework="pytest", status="passed",
                cases=[CaseRecord("test_ok", "passed"), CaseRecord("test_invalid", "unknown")],
            )
        assert store.get_analysis(first)["test_executions"] == []
        execution_id = store.record_execution(first, phase="head", framework="pytest", status="passed")
        with pytest.raises(ValueError, match="Execution does not match"):
            store.add_artifact(second, filename="junit.xml", content="<testsuite />",
                               kind="junit_xml", execution_id=execution_id)
        with pytest.raises(ValueError, match="filename"):
            store.add_artifact(first, filename="../escape.txt", content="ignored", kind="log")
        assert not (store.directory / "artifacts").exists()


def test_redaction_covers_sqlite_and_artifacts(tmp_path, monkeypatch):
    configured = "private-fixture-credential-0123"
    embedded = "embedded-fixture-credential-0456"
    bearer = "another-fixture-credential-0789"
    argument = "fixture-api-argument"
    monkeypatch.setenv("GEMINI_API_KEY", configured)
    storage = tmp_path / "store"
    with AnalysisStore(storage) as store:
        analysis_id = store.create_analysis(
            tmp_path, options={"apiKey": embedded, "nested": [{"error": f"Authorization: Bearer {bearer}"}]},
        )
        store.record_execution(
            analysis_id, phase="head", framework="pytest", status="failed",
            cases=[CaseRecord("test_fails", "failed", error=configured)],
            command=["pytest", "--api-key", argument],
        )
        store.record_llm_call(
            analysis_id, task="diagnosis", provider="openrouter", model="fixture",
            status="failed", error=configured, details={"authorization": bearer},
        )
        store.add_artifact(
            analysis_id, filename="stderr.txt", kind="log",
            content=f"GROQ_API_KEY={embedded}\nAuthorization: Bearer {bearer}\n{configured}\n",
        )
        store.update_analysis(analysis_id, error=configured)
        data = store.get_analysis(analysis_id)
        assert "[REDACTED]" in json.dumps(data)
    for path in storage.rglob("*"):
        if path.is_file():
            contents = path.read_bytes()
            for secret in (configured, embedded, bearer, argument):
                assert secret.encode() not in contents


def test_compatible_provider_calls_record_actual_model_and_attempt(tmp_path, monkeypatch):
    sent = []
    key = "fixture-provider-key-to-redact"
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("TESTREPAIR_API_KEY", key)
    monkeypatch.setenv("TESTREPAIR_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("TESTREPAIR_RESPONSE_FORMAT", "json_object")
    proposal = {
        "schema_version": "1.0", "scenario_id": "S07", "diagnosis": "bug_probable",
        "justification": "L'emprunt augmente le stock.", "missing_information": [], "patch": None,
    }

    def open_response(request, *, timeout):
        sent.append(request.full_url)
        if len(sent) == 1:
            raise HTTPError(
                request.full_url, 429, "Fixture rate limit", {"Retry-After": "0"},
                io.BytesIO(b'{"error":{"code":"rate_limit_exceeded"}}'),
            )
        return io.BytesIO(json.dumps({
            "model": "provider-reported-model",
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(proposal)}}],
            "usage": {"prompt_tokens": 18, "completion_tokens": 7},
        }).encode())

    monkeypatch.setattr(real_provider.http_transport, "open_request", open_response)
    storage = tmp_path / "db"
    results = tmp_path / "legacy"
    assert main([
        "run", "S07", "--backend", "ai", "--model", "openai/gpt-oss-20b", "--max-attempts", "1",
        "--scenarios", str(REPO / "scenarios"), "--results", str(results), "--storage-dir", str(storage),
    ]) == 0
    assert sent == ["https://api.groq.com/openai/v1/chat/completions"] * 2
    with AnalysisStore(storage) as store:
        row, = store.history()
        data = store.get_analysis(row["id"])
    rejected, call = data["llm_calls"]
    assert (rejected["provider"], rejected["model"], rejected["attempt"]) == ("groq", "openai/gpt-oss-20b", 1)
    assert (rejected["status"], rejected["details"]["fallback_reason"]) == ("provider_error", "rate_limit")
    assert rejected["duration_seconds"] >= 0
    assert call["details"]["request_index"] == 2
    assert (call["provider"], call["model"], call["attempt"]) == ("groq", "provider-reported-model", 1)
    assert (call["input_tokens"], call["output_tokens"], call["status"]) == (18, 7, "completed")
    assert call["details"]["requests"][0]["status_code"] == 200
    assert data["diagnoses"][0]["provider"] == "groq"
    assert key not in json.dumps(data)
    assert all(key.encode() not in path.read_bytes() for path in results.rglob("*") if path.is_file())
