"""Exercise the local HTTP contract against transient projects and real SQLite."""

import json
import os
import shutil
from io import BytesIO
from time import monotonic, sleep
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from examples.dashboard_demo import make_project
from testrepair.ai import http_transport
from testrepair.ai.configuration import DEFAULT_MODELS
from testrepair.api.server import create_app
from testrepair.cli import main
from testrepair.persistence import AnalysisStore


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    for name in os.environ.copy():
        if name.startswith("TESTREPAIR_") and name not in {
            "TESTREPAIR_JAVA_NATIVE", "TESTREPAIR_MAVEN_REPOSITORY",
        } or name in {"GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"}:
            monkeypatch.delenv(name)
    monkeypatch.setenv("TESTREPAIR_CONFIG_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def client(storage):
    return TestClient(create_app(storage), base_url="http://localhost")


def payload(response, expected=200):
    assert response.status_code == expected, response.text
    return response.json()


def start(api, project, **options):
    response = api.post("/api/analyses", json={"path": str(project), "trust_project": True, **options})
    data = payload(response, 202)
    assert response.headers["location"] == "/api/analyses/" + data["id"] + "/status"
    assert data["activity"]["state"] == "queued"
    return "/api/analyses/" + data["id"]


def observe(api, path, predicate, timeout=40):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        snapshot = payload(api.get(path + "/status"))
        if predicate(snapshot["activity"]):
            return snapshot
        sleep(0.05)
    pytest.fail("The operation did not reach the expected state: " + str(snapshot))


def finished(api, path, task="analyze", expected="completed", timeout=40):
    snapshot = observe(api, path, lambda activity: activity["task"] == task and
                       activity["state"] not in {"queued", "running", "cancelling"}, timeout)
    assert snapshot["activity"]["state"] == expected, snapshot
    return snapshot


def tree(project):
    return {file.relative_to(project): file.read_bytes() for file in project.rglob("*") if file.is_file()}


def test_startup_and_http_errors(tmp_path, monkeypatch, caplog):
    storage = tmp_path / "storage"
    app = create_app(storage)
    secret = "a-fixture-value-which-must-not-be-logged"
    with TestClient(app, base_url="http://localhost") as api:
        assert payload(api.get("/healthz")) == {"status": "ok"}
        assert (storage / "testrepair.db").is_file()
        assert payload(api.get("/api/dashboard/summary"))["total_analyses"] == 0
        assert "/api/analyses" in payload(api.get("/openapi.json"))["paths"]
        assert api.get("/docs").status_code == 200
        assert api.get("/api/projects/42").status_code == 404
        assert api.get("/api/analyses/" + "a" * 32).status_code == 404
        assert api.get("/api/analyses/not-a-uuid").status_code == 422
        assert api.get("/api/analyses?since=2026-12-20&until=2026-12-01").status_code == 422
        assert api.post("/api/projects/detect", json={"path": str(tmp_path / "absent")}).status_code == 422
        assert api.post("/api/analyses", json={"path": str(tmp_path)}).status_code == 422
        assert api.get("/healthz", headers={"Host": "untrusted.invalid"}).status_code == 400
        denied = api.put("/api/settings/llm", headers={"Origin": "https://untrusted.invalid"}, json={})
        assert payload(denied, 403)["code"] == "origin_denied"
        allowed = api.options("/api/settings/llm", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "PUT",
        })
        assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"

        def broken():
            raise RuntimeError(secret)

        monkeypatch.setattr(app.state.store, "dashboard", broken)
        assert payload(api.get("/api/dashboard/summary"), 500)["code"] == "internal_error"
    assert secret not in caplog.text


def test_python_workflow_remains_readable_after_restart_and_source_moves(tmp_path):
    project = make_project(tmp_path / "Projet API Café")
    original = tree(project)
    storage = tmp_path / "storage"
    with client(storage) as api:
        detection = payload(api.post("/api/projects/detect", json={"path": str(project)}))
        assert detection["project"]["language"] == "python"
        assert detection["project"]["test_framework"] == "pytest"
        assert detection["git"]["is_repository"] is False
        assert payload(api.get("/api/projects"))["total"] == 0
        path = start(api, project, requirements_file="README.md")
        assert finished(api, path)["status"] == "completed"
        detail = payload(api.get(path))
        assert detail["project"]["local_path"] == str(project)
        assert detail["options"]["execution"]["workspace"]["mode"] == "copy"
        recorded = detail["test_executions"][0]
        assert recorded["phase"] == "head" and recorded["status"] == "failed"
        assert recorded["command"] and {case["status"] for case in recorded["test_cases"]} == {"failed", "passed"}
        diagnosis = payload(api.get(path + "/diagnosis"))
        assert diagnosis["business_categories"] == {"bug_probable": 1}
        assert diagnosis["diagnostics"][0]["evidence"]
        patch = payload(api.get(path + "/patch"))["patch"]
        assert patch["review_status"] == "pending_review"
        assert "-    return 1\n+    return 2" in patch["diff"]
        body = {"patch_id": patch["id"]}
        assert api.get(path + "/patch?patch_id=99999").status_code == 404
        assert api.get(path + "/report?patch_id=99999").status_code == 404
        assert api.post(path + "/patch/apply", json=body).status_code == 409
        assert api.post(path + "/patch/approve", json=body).status_code == 422
        reviewed = payload(api.post(path + "/patch/approve", json=body | {"confirm": True, "note": "Relu"}))
        assert reviewed["review_status"] == "approved" and reviewed["application_status"] == "proposed"
        assert api.post(path + "/patch/validate", json=body | {"trust_project": True}).status_code == 409
        payload(api.post(path + "/patch/apply", json=body), 202)
        finished(api, path, "apply")
        applied = payload(api.get(path + "/patch"))["patch"]
        assert applied["application_status"] == "applied"
        assert api.post(path + "/patch/validate", json=body).status_code == 422
        payload(api.post(path + "/patch/validate", json=body | {"trust_project": True}), 202)
        finished(api, path, "validate")
        validated = payload(api.get(path + "/patch"))["validations"][-1]
        assert validated["status"] == "passed"
        assert validated["details"]["full"]["status"] == validated["details"]["targeted"]["status"] == "passed"
        assert validated["details"]["comparison"]["regressions"] == []
        assert tree(project) == original
        name_query = "Café"
        history = payload(api.get("/api/analyses", params={
            "q": name_query, "language": "python", "category": "bug_probable", "status": "completed",
            "execution_status": "failed", "project_id": detail["project"]["id"], "limit": 1,
        }))
        assert history["total"] == 1 and history["items"][0]["id"] == detail["id"]
        assert payload(api.get("/api/analyses?limit=1&offset=1"))["items"] == []
        assert payload(api.get("/api/analyses?language=java"))["total"] == 0
        assert payload(api.get("/api/analyses?until=2000-01-01"))["total"] == 0
        assert payload(api.get("/api/projects/" + str(detail["project"]["id"])))["last_analysis_id"] == detail["id"]
        summary = payload(api.get("/api/dashboard/summary"))
        assert summary["statuses"]["completed"] == 1 and summary["diagnoses"]["bug_probable"] == 1
        assert summary["proposed_patches"] == summary["validated_patches"] == summary["repair_success_rate"] == 1
        assert summary["average_execution_seconds"] > 0 and summary["providers"] == []
    assert tree(project.rename(tmp_path / "moved")) == original
    with client(storage) as api:
        report = payload(api.get(path + "/report?download=true"))
        assert report["validation"]["status"] == "passed"
        markdown = api.get(path + "/report?format=markdown&download=true")
        assert markdown.status_code == 200 and "attachment" in markdown.headers["content-disposition"]
        assert detail["id"] in markdown.text
        files = payload(api.get(path + "/artifacts"))
        result = api.get(path + "/artifacts/" + files[0]["id"])
        assert result.status_code == 200 and len(result.content) == files[0]["size_bytes"]
        diff = api.get(path + "/patch/export", params=body)
        assert diff.status_code == 200 and diff.text == patch["diff"]
        assert api.delete(path).status_code == 204
        assert api.get(path + "/report").status_code == 404


def test_rejected_patch_and_rotated_key_do_not_leak(tmp_path, caplog):
    project = make_project(tmp_path / "project")
    storage = tmp_path / "store"
    submitted_key = "api-test-only-rotated-private-value"
    with client(storage) as api:
        path = start(api, project)
        finished(api, path)
        patch = payload(api.get(path + "/patch"))["patch"]
        payload(api.put("/api/settings/llm", json={"providers": [{"name": "openrouter", "key": submitted_key}]}))
        reject = payload(api.post(path + "/patch/reject", json={
            "patch_id": patch["id"], "confirm": True, "note": "Do not persist " + submitted_key,
        }))
        assert reject["review_status"] == "rejected"
        assert reject["details"]["review"]["note"] == "Do not persist [REDACTED]"
        assert api.post(path + "/patch/apply", json={"patch_id": patch["id"]}).status_code == 409
        assert submitted_key not in api.get(path + "/report?download=true").text
    assert submitted_key.encode() not in (storage / "testrepair.db").read_bytes()
    assert submitted_key not in caplog.text


def test_llm_configuration_masking_policy_and_explicit_mocked_probe(tmp_path, monkeypatch, caplog):
    secret = "fixture-groq-connection-value"
    calls = []

    def fake_http(request, *, timeout):
        calls.append((request.method, timeout))
        return BytesIO(json.dumps({
            "model": DEFAULT_MODELS["groq"],
            "choices": [{"finish_reason": "stop", "message": {"content": '{"status":"ok"}'}}],
        }).encode())

    monkeypatch.setattr(http_transport, "open_request", fake_http)
    monkeypatch.setenv("TESTREPAIR_TEST_TIMEOUT", "37")
    storage = tmp_path / "store"
    config = tmp_path / "private"
    with client(storage) as api:
        defaults = payload(api.get("/api/settings/llm"))
        assert defaults["runtime"]["test_timeout"] == 37
        runtime = defaults["runtime"] | {"provider_timeout": 11, "test_timeout": 12, "failover": "first"}
        response = api.put("/api/settings/llm", json={
            "order": ["gemini", "groq"], "providers": [{
                "name": "groq", "model": DEFAULT_MODELS["groq"], "key": secret, "free_tier_confirmed": True,
            }], "runtime": runtime,
        })
        updated = payload(response)
        assert secret not in response.text
        assert updated["order"] == ["gemini", "groq"] and updated["runtime"]["failover"] == "first"
        assert updated["runtime"]["test_timeout"] == 37
        groq = next(row for row in updated["providers"] if row["name"] == "groq")
        assert groq["credential_source"] == "local" and groq["credential_configured"]
        assert "key" not in groq and groq["state"] == "configured"
        forbidden = api.put("/api/settings/llm", json={
            "providers": [{"name": "openrouter", "model": "vendor/paid", "key": "fixture-never-written"}],
        })
        assert forbidden.status_code == 422 and "fixture-never-written" not in forbidden.text
        assert api.post("/api/settings/llm/test", json={"provider": "groq"}).status_code == 422
        assert calls == []
        probe = payload(api.post("/api/settings/llm/test", json={"provider": "groq", "confirm": True}))
        assert probe["status"] == "responded" and calls == [("POST", 11)]
        monkeypatch.setenv("TESTREPAIR_GROQ_MODEL", "model-outside-policy")
        groq = next(row for row in payload(api.get("/api/settings/llm"))["providers"] if row["name"] == "groq")
        assert groq["model"] is None and groq["state"] == "model_not_free"
    assert secret in (config / ".env.providers").read_text()
    assert "fixture-never-written" not in (config / ".env.providers").read_text()
    assert secret.encode() not in (storage / "testrepair.db").read_bytes()
    assert secret not in caplog.text


def test_release_uses_groq_only_for_api_and_cli_even_with_legacy_credentials(tmp_path, monkeypatch, capsys, caplog):
    project = make_project(tmp_path / "project")
    storage = tmp_path / "store"
    secret = "fixture-private-groq-key"
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "gemini,groq,openrouter,ollama")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-private-gemini-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-private-openrouter-key")
    monkeypatch.setenv("TESTREPAIR_GEMINI_FREE_TIER_CONFIRMED", "true")
    monkeypatch.setenv("TESTREPAIR_OLLAMA_MODEL", "fixture-model")
    monkeypatch.setenv("GROQ_API_KEY", secret)
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.setenv("TESTREPAIR_PROVIDER_FAILOVER", "first")
    calls = []
    failure = (401, "invalid_api_key")

    def failing_http(request, *, timeout):
        assert request.host == "api.groq.com"
        calls.append(request.host)
        if failure is None:
            raise TimeoutError(secret)
        status, code = failure
        body = json.dumps({"error": {"code": code, "message": secret}}).encode()
        raise HTTPError(request.full_url, status, secret, {}, BytesIO(body))

    monkeypatch.setattr(http_transport, "open_request", failing_http)
    with client(storage) as api:
        settings = payload(api.get("/api/settings/llm"))
        assert [provider["name"] for provider in settings["providers"] if provider["enabled"]] == ["groq"]
        for name in ("gemini", "openrouter"):
            assert api.post("/api/settings/llm/test", json={"provider": name, "confirm": True}).status_code == 422
        assert calls == []
        path = start(api, project, backend="ai")
        finished(api, path)
        report = payload(api.get(path + "/report"))
        assert report["diagnosis"]["advisor"]["fallback_reason"] == "authentication_error"
        assert report["diagnosis"]["diagnostics"]
        assert [entry["provider"] for entry in report["llm_calls"]] == ["groq"]
        assert len(calls) == 1 and secret not in json.dumps(report)

        for failure, reason in [
            ((401, "invalid_api_key"), "authentication_error"), ((429, "rate_limit"), "rate_limit"),
            ((429, "insufficient_quota"), "quota_exhausted"), (None, "timeout"), ((503, "busy"), "provider_unavailable"),
        ]:
            result = api.post("/api/settings/llm/test", json={"provider": "groq", "confirm": True})
            assert payload(result)["reason"] == reason and secret not in result.text
    identifier = path.rsplit("/", 1)[1]
    assert main(["diagnose", identifier, "--backend", "ai", "--storage-dir", str(storage)]) == 0
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["advisor"]["fallback_reason"] == "provider_unavailable"
    assert [attempt["provider"] for attempt in report["advisor"]["attempts"]] == ["groq"]
    assert len(calls) == 7
    assert secret not in output and secret not in caplog.text
    assert secret.encode() not in (storage / "testrepair.db").read_bytes()


def test_cancellation_is_persisted(tmp_path):
    project = make_project(tmp_path / "slow")
    (project / "checks" / "test_slow.py").write_text("import time\n\ndef test_slow():\n    time.sleep(60)\n")
    storage = tmp_path / "store"
    with client(storage) as api:
        path = start(api, project, timeout=90)
        observe(api, path, lambda activity: activity["stage"] == "testing")
        assert api.delete(path).status_code == 409
        payload(api.post(path + "/cancel"), 202)
        assert finished(api, path, expected="cancelled")["status"] == "cancelled"
        assert api.post(path + "/cancel").status_code == 409
    with client(storage) as api:
        assert payload(api.get(path + "/status"))["activity"]["state"] == "cancelled"


def test_restart_recovers_stale_activity_and_excludes_a_second_server(tmp_path):
    storage = tmp_path / "store"
    with AnalysisStore(storage) as store:
        identifier = store.create_analysis(tmp_path / "interrupted", status="running", activity={
            "task": "analyze", "state": "running", "stage": "testing", "updated_at": "2026-01-01T00:00:00Z",
        })
    with client(storage) as api:
        with pytest.raises(RuntimeError, match="already using this storage"):
            with client(storage):
                pytest.fail("A second server acquired the same storage.")
        recovered = payload(api.get("/api/analyses/" + identifier + "/status"))
        assert recovered["activity"]["state"] == "interrupted" and recovered["status"] == "failed"


@pytest.mark.skipif(os.getenv("TESTREPAIR_JAVA_NATIVE") != "1", reason="native toolchain and hydrated caches required")
def test_api_executes_generated_junit_project(tmp_path):
    if not shutil.which("mvn") or not shutil.which("javac"):
        pytest.skip("Maven or JDK unavailable")
    project = tmp_path / "Java API"
    test = project / "src/test/java/lab/BillingTest.java"
    test.parent.mkdir(parents=True)
    test.write_text("""package lab;
      import org.junit.jupiter.api.Test;
      import static org.junit.jupiter.api.Assertions.assertEquals;
      class BillingTest { @Test void provesContract() { assertEquals(2, 1 + 1); } }
    """, encoding="utf-8")
    (project / "pom.xml").write_text("""<project>
      <modelVersion>4.0.0</modelVersion><groupId>lab</groupId><artifactId>api</artifactId><version>1</version>
      <properties><maven.compiler.release>17</maven.compiler.release></properties>
      <dependencies><dependency><groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId>
      <version>5.11.4</version><scope>test</scope></dependency></dependencies>
      <build><plugins><plugin><artifactId>maven-compiler-plugin</artifactId><version>3.13.0</version></plugin>
      <plugin><artifactId>maven-surefire-plugin</artifactId><version>3.5.2</version></plugin></plugins></build>
    </project>""", encoding="utf-8")
    original = tree(project)
    with client(tmp_path / "store") as api:
        detected = payload(api.post("/api/projects/detect", json={"path": str(project)}))
        assert detected["project"]["java"]["status"] == "ready"
        path = start(api, project, java_test="lab.BillingTest", timeout=120)
        finished(api, path, timeout=130)
        execution = payload(api.get(path))["test_executions"][0]
        assert detected["project"]["java"]["junit5"] is True
        assert execution["status"] == "passed" and execution["framework"] == "junit"
        assert execution["test_cases"][0]["name"] == "provesContract"
    assert tree(project) == original
