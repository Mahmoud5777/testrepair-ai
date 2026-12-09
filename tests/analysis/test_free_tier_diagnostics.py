"""Exercise the real provider registry, mocked HTTP, and SQLite history together."""

import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.response import addinfourl

import pytest

from testrepair.ai import http_transport
from testrepair.ai.configuration import DEFAULT_MODELS
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.persistence import AnalysisStore, CaseRecord


KEYS = {name: f"private-fixture-key-for-{name}" for name in DEFAULT_MODELS}
HOSTS = {"api.groq.com": "groq", "generativelanguage.googleapis.com": "gemini", "openrouter.ai": "openrouter",
         "127.0.0.1:11434": "ollama"}
DECISION = {
    "case": "d1", "hypothesis": "type_incompatibility", "evidence": ["e1"],
    "confidence": "high", "alternatives": ["invalid_input_or_api"],
}
VALID = json.dumps({"decisions": [DECISION]})
ABSTENTION = {"case": "d1", "category": "uncertain", "evidence": []}
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
REAL_OPEN_REQUEST = http_transport.open_request


@pytest.fixture(autouse=True)
def clean_configuration(tmp_path, monkeypatch):
    home = tmp_path / "testrepair-home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("TESTREPAIR_PROVIDER_ORDER", raising=False)
    monkeypatch.delenv("TESTREPAIR_OLLAMA_MODEL", raising=False)
    for name in DEFAULT_MODELS:
        monkeypatch.delenv(f"{name.upper()}_API_KEY", raising=False)
        monkeypatch.delenv(f"TESTREPAIR_{name.upper()}_MODEL", raising=False)
        monkeypatch.delenv(f"TESTREPAIR_{name.upper()}_FREE_TIER_CONFIRMED", raising=False)
    monkeypatch.setattr(http_transport, "open_request", lambda *args, **kwargs: pytest.fail("Unexpected HTTP request"))


@pytest.fixture
def credentials(monkeypatch):
    for name, key in KEYS.items():
        monkeypatch.setenv(f"{name.upper()}_API_KEY", key)
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.setenv("TESTREPAIR_GEMINI_FREE_TIER_CONFIRMED", "true")


@pytest.fixture
def saved_analysis(tmp_path):
    target = tmp_path / "python app"
    target.mkdir()
    (target / "private_calc.py").write_text("def total(n):\n    return n + '1'\n", encoding="utf-8")
    with AnalysisStore(tmp_path / "storage") as store:
        analysis = store.create_analysis(target, language="python")
        store.record_execution(
            analysis, phase="head", framework="pytest", status="failed",
            cases=[CaseRecord(
                "test_private_identifier", "failed", error="TypeError: incompatible operands",
                stack_trace="private_calc.py:2: TypeError",
            )],
        )
        yield store, analysis


def _success(provider, content=VALID, **fields):
    if provider == "gemini":
        # Gemini can return more than one text part, plus internal thought parts.
        result = {
            "candidates": [{"content": {"parts": [
                {"text": "not part of JSON", "thought": True}, {"text": content[:19]}, {"text": content[19:]},
            ]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 170, "candidatesTokenCount": 24},
        }
    else:
        result = {
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 170, "completion_tokens": 24, "cost": 0},
        }
    return io.BytesIO(json.dumps(result | fields).encode())


def _http_error(code, /, **details):
    return HTTPError(GROQ_URL, code, "fixture HTTP error", {}, io.BytesIO(json.dumps({"error": details}).encode()))


@pytest.fixture
def mock_http(monkeypatch):
    def install(*replies):
        pending = iter(replies)
        calls = []

        def open_request(request, *, timeout):
            provider = HOSTS[request.host]
            calls.append((provider, request, json.loads(request.data), timeout))
            reply = next(pending, None)
            assert reply is not None, "Unexpected call after the planned requests"
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(http_transport, "open_request", open_request)
        return calls

    return install


def _diagnose(saved_analysis, **kwargs):
    store, analysis = saved_analysis
    report = DiagnosticService(store).diagnose(analysis, backend="ai", ai_timeout=3, **kwargs)
    return report, store.get_analysis(analysis)["llm_calls"]


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize("provider", list(DEFAULT_MODELS))
def test_each_free_provider_returns_a_valid_diagnosis(provider, mock_http, saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", provider)
    calls = mock_http(_success(provider))
    report, history = _diagnose(saved_analysis)
    name, request, payload, timeout = calls[0]
    assert name == provider and timeout == 3 and len(calls) == 1
    if provider == "gemini":
        assert request.full_url == f"https://generativelanguage.googleapis.com/v1beta/models/{DEFAULT_MODELS[provider]}:generateContent"
        assert request.get_header("X-goog-api-key") == KEYS[provider]
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        assert not request.has_header("Authorization")
        prompt = payload["contents"][0]["parts"][0]["text"]
    else:
        assert request.get_header("Authorization") == f"Bearer {KEYS[provider]}"
        assert payload["model"] == DEFAULT_MODELS[provider]
        prompt = payload["messages"][0]["content"]
        if provider == "groq":
            assert request.full_url == GROQ_URL
            assert payload["response_format"] == {"type": "json_object"}
        else:
            assert request.full_url == "https://openrouter.ai/api/v1/chat/completions"
            assert payload["provider"] == {
                "allow_fallbacks": False, "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
            assert {"models", "route", "reasoning_effort", "max_completion_tokens"}.isdisjoint(payload)
    for private in (*KEYS.values(), "private_calc.py", "test_private_identifier", "incompatible operands"):
        assert private not in prompt
    diagnostic, = report["diagnostics"]
    call, = history
    assert diagnostic["analysis_backend"] == "ai" and diagnostic["confidence"] == "medium"
    assert report["advisor"]["provider"] == call["provider"] == provider
    assert call["model"] == DEFAULT_MODELS[provider] and call["attempt"] == 1
    assert call["status"] == "accepted" and call["duration_seconds"] >= 0
    assert (call["input_tokens"], call["output_tokens"]) == (170, 24)
    assert call["details"]["fallback_reason"] is None


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize(("provider", "model_field"), [("groq", "model"), ("gemini", "modelVersion"), ("openrouter", "model")])
def test_requested_and_reported_model_are_recorded_separately(
    provider, model_field, mock_http, saved_analysis, monkeypatch,
):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", provider)
    mock_http(_success(provider, **{model_field: "fixture-served-v3"}))
    report, history = _diagnose(saved_analysis)
    advisor = report["advisor"]
    assert advisor["requested_model"] == DEFAULT_MODELS[provider]
    assert advisor["served_model"] == "fixture-served-v3"
    attempt, = advisor["attempts"]
    call, = history
    assert attempt["call_id"] == call["id"] and attempt["duration_seconds"] == call["duration_seconds"]
    assert call["details"]["requested_model"] == DEFAULT_MODELS[provider]
    assert call["details"]["served_model"] == advisor["served_model"]


def test_ollama_uses_loopback_only_with_explicit_local_configuration(mock_http, saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "ollama")
    monkeypatch.setenv("TESTREPAIR_OLLAMA_MODEL", "fixture-model:latest")
    calls = mock_http(io.BytesIO(json.dumps({
        "message": {"content": VALID}, "model": "fixture-model:resolved", "done": True, "done_reason": "stop",
        "prompt_eval_count": 13, "eval_count": 4,
    }).encode()))
    report, history = _diagnose(saved_analysis)
    (name, request, payload, timeout), = calls
    assert name == "ollama" and timeout == 3
    assert request.full_url == "http://127.0.0.1:11434/api/chat"
    assert not request.has_header("Authorization")
    assert payload["model"] == "fixture-model:latest" and payload["format"] == "json"
    assert payload["stream"] is False
    assert report["advisor"]["served_model"] == "fixture-model:resolved"
    assert history[0]["input_tokens"] == 13 and history[0]["output_tokens"] == 4 and history[0]["cost"] is None


def test_ollama_rejects_cloud_model_tags_before_http(saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "ollama")
    monkeypatch.setenv("TESTREPAIR_OLLAMA_MODEL", "fixture-model:cloud")
    report, history = _diagnose(saved_analysis)
    assert report["advisor"]["skipped_providers"] == {"ollama": "invalid_local_model"}
    assert history == []


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize("provider,failures", [
    ("gemini", ("authentication_error",)),
    ("openrouter", ("authentication_error", "quota_exhausted")),
])
def test_sequential_failover_stops_at_first_valid_response(provider, failures, mock_http, saved_analysis):
    replies = [_http_error(401), _http_error(429, status="RESOURCE_EXHAUSTED")][:len(failures)]
    calls = mock_http(*replies, _success(provider))
    report, history = _diagnose(saved_analysis)
    assert [call[0] for call in calls] == list(DEFAULT_MODELS)[:len(failures) + 1]
    assert report["advisor"]["provider"] == provider
    assert [row["details"]["fallback_reason"] for row in history] == [*failures, None]
    assert [row["attempt"] for row in history] == list(range(1, len(calls) + 1))
    assert all(row["duration_seconds"] >= 0 for row in history)


@pytest.mark.usefixtures("credentials")
def test_valid_abstention_stops_after_one_provider_attempt(mock_http, saved_analysis):
    calls = mock_http(_success("groq", json.dumps({"decisions": [ABSTENTION]})))
    report, history = _diagnose(saved_analysis)
    assert [call[0] for call in calls] == ["groq"]
    attempt, = history
    assert attempt["status"] == "accepted" and attempt["details"]["fallback_reason"] is None
    assert report["advisor"]["abstained_count"] == 1
    diagnostic, = report["diagnostics"]
    assert diagnostic["ai"]["status"] == "abstained"
    assert diagnostic["contract"]["business_category"] == "uncertain"


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize("invalid_change", [
    {"evidence": ["req-invented"]},
    {"file": "fake.py", "line": 400, "execution_id": 15},
    {"category": "environment_error"},
])
def test_invalid_abstention_still_triggers_failover(invalid_change, mock_http, saved_analysis):
    responses = [_success("groq", json.dumps({"decisions": [ABSTENTION | invalid_change]})), _success("gemini")]
    calls = mock_http(*responses)
    report, history = _diagnose(saved_analysis)
    assert [call[0] for call in calls] == ["groq", "gemini"]
    assert history[0]["details"]["fallback_reason"] == "schema_validation_failed"
    assert report["advisor"]["abstained_count"] == 0


@pytest.mark.usefixtures("credentials")
def test_execution_environment_error_is_recorded_without_provider_attempt(tmp_path, mock_http):
    calls = mock_http()
    with AnalysisStore(tmp_path / "store") as store:
        analysis_id = store.create_analysis(tmp_path, language="python")
        store.record_execution(
            analysis_id, phase="head", framework="pytest", status="environment_error", error="Interpreter missing.",
        )
        report, history = _diagnose((store, analysis_id))
        contract = report["diagnostics"][0]["contract"]
    assert calls == history == []
    assert contract["technical_status"] == "environment_error"
    assert contract["business_category"] is None


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize("failure,reason,status", [
    ("bad_http_json", "invalid_json", "invalid_response"),
    ("bad_model_json", "invalid_json", "invalid_response"),
    ("bad_schema", "schema_validation_failed", "invalid_response"),
    ("empty_envelope", "invalid_response", "invalid_response"),
    ("timeout", "timeout", "timeout"),
    ("wrapped_timeout", "timeout", "timeout"),
    ("rate_limit", "rate_limit", "unavailable"),
    ("quota", "quota_exhausted", "unavailable"),
    ("auth", "authentication_error", "unavailable"),
    ("redirect", "redirect_blocked", "unavailable"),
])
def test_each_failure_advances_to_the_next_provider(failure, reason, status, mock_http, saved_analysis):
    replies = {
        "bad_http_json": io.BytesIO(b"<html>provider outage</html>"),
        "bad_model_json": _success("groq", '{"decisions":'),
        "bad_schema": _success("groq", json.dumps({"decisions": [DECISION | {"evidence": ["invented"]}]})),
        "empty_envelope": io.BytesIO(b"{}"),
        "timeout": TimeoutError("fixture"),
        "wrapped_timeout": URLError(TimeoutError("fixture")),
        "rate_limit": _http_error(429, code="rate_limit_exceeded"),
        "quota": _http_error(429, code="insufficient_quota"),
        "auth": _http_error(403),
        "redirect": _http_error(302),
    }
    calls = mock_http(replies[failure], _success("gemini"))
    report, history = _diagnose(saved_analysis)
    assert [call[0] for call in calls] == ["groq", "gemini"]
    assert (history[0]["status"], history[0]["details"]["fallback_reason"]) == (status, reason)
    assert report["advisor"]["status"] == "accepted"


@pytest.mark.usefixtures("credentials")
def test_every_provider_unavailable_preserves_the_deterministic_diagnosis(mock_http, saved_analysis):
    calls = mock_http(
        _http_error(503), _http_error(400, details=[{"reason": "API_KEY_INVALID"}]),
        URLError("fixture DNS failure"),
    )
    store, analysis = saved_analysis
    baseline = DiagnosticService(store).diagnose(analysis)
    report, history = _diagnose(saved_analysis)
    assert [call[0] for call in calls] == list(DEFAULT_MODELS)
    assert [row["details"]["fallback_reason"] for row in history] == [
        "provider_unavailable", "authentication_error", "network_error",
    ]
    assert report["analysis_backend"] == "deterministic_fallback"
    assert report["advisor"]["fallback_reason"] == "network_error"
    assert report["diagnostics"][0]["deterministic"] == baseline["diagnostics"][0]["deterministic"]


@pytest.mark.usefixtures("credentials")
def test_environment_order_and_model_override_apply_to_the_first_provider(mock_http, saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "gemini,openrouter")
    monkeypatch.setenv("TESTREPAIR_OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
    calls = mock_http(_http_error(429), _success("openrouter"))
    report, history = _diagnose(saved_analysis, model="gemini-2.5-flash-lite")
    assert [call[0] for call in calls] == ["gemini", "openrouter"]
    assert "gemini-2.5-flash-lite:generateContent" in calls[0][1].full_url
    assert calls[1][2]["model"] == report["advisor"]["model"] == "openai/gpt-oss-120b:free"
    assert history[0]["model"] == "gemini-2.5-flash-lite"


@pytest.mark.usefixtures("credentials")
@pytest.mark.parametrize("provider,model", [
    ("groq", "gpt-4o-mini"),
    ("gemini", "gemini-3.1-pro-preview"),
    ("openrouter", "google/gemma-4-31b-it"),
])
def test_models_outside_free_policy_are_rejected_before_http(provider, model, saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", provider)
    report, history = _diagnose(saved_analysis, model=model)
    assert report["advisor"]["skipped_providers"] == {provider: "model_not_free"}
    assert report["analysis_backend"] == "deterministic_fallback"
    assert history == []


@pytest.mark.parametrize("provider", ("groq", "gemini"))
def test_key_alone_cannot_authorize_a_billable_account(provider, saved_analysis, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", provider)
    monkeypatch.setenv(f"{provider.upper()}_API_KEY", KEYS[provider])
    report, history = _diagnose(saved_analysis)
    assert report["advisor"]["skipped_providers"] == {provider: "free_tier_unconfirmed"}
    assert history == []


def test_openrouter_charge_in_response_is_rejected(credentials, saved_analysis, mock_http, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "openrouter")
    mock_http(_success("openrouter", usage={"cost": 0.13}))
    report, history = _diagnose(saved_analysis)
    assert report["analysis_backend"] == "deterministic_fallback"
    assert history[0]["details"]["fallback_reason"] == "unexpected_cost"


def test_local_credentials_and_untrusted_provider_content_stay_out_of_sqlite(tmp_path, mock_http, capsys, monkeypatch):
    configuration = Path.home() / ".testrepair-ai" / ".env.providers"
    configuration.parent.mkdir(mode=0o700)
    configuration.write_text(
        "TESTREPAIR_PROVIDER_ORDER=groq,openrouter\n"
        "TESTREPAIR_GROQ_FREE_TIER_CONFIRMED=true\n"
        f'GROQ_API_KEY="{KEYS["groq"]}"\nOPENROUTER_API_KEY={KEYS["openrouter"]}\n',
        encoding="utf-8-sig",
    )
    configuration.chmod(0o600)
    storage = tmp_path / "store"
    mock_http(
        _http_error(401, message=f"echo {KEYS['groq']}", code=KEYS["groq"]),
        _success("openrouter", model=KEYS["openrouter"]),
    )
    with AnalysisStore(storage) as store:
        analysis = store.create_analysis(tmp_path, language="python")
        store.record_execution(analysis, phase="head", framework="pytest", status="failed", cases=[
            CaseRecord("test_failure", "failed", error=f"TypeError: {KEYS['groq']}", stack_trace="TypeError"),
        ])
        calls = _diagnose((store, analysis))[1]
        assert calls[0]["details"]["fallback_reason"] == "authentication_error"
        assert calls[1]["provider"] == "openrouter"
    with AnalysisStore(storage) as reopened:
        saved = reopened.get_analysis(analysis)
        assert saved["llm_calls"] == calls
        assert saved["failure_reports"][0]["advisor"]["model"] == DEFAULT_MODELS["openrouter"]
    assert saved["failure_reports"][0]["advisor"]["served_model"] is None
    output = capsys.readouterr()
    for key in KEYS.values():
        assert key not in json.dumps(saved) + output.out + output.err
        assert key.encode() not in (storage / "testrepair.db").read_bytes()
    monkeypatch.setenv("GROQ_API_KEY", "different-environment-key")
    remaining = mock_http(_success("openrouter"))
    with AnalysisStore(storage) as store:
        report, _ = _diagnose((store, analysis))
    assert report["advisor"]["skipped_providers"] == {"groq": "free_tier_unconfirmed"}
    assert [call[0] for call in remaining] == ["openrouter"]


def test_working_directory_env_file_is_ignored(saved_analysis, tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        f"OPENROUTER_API_KEY={KEYS['openrouter']}\nTESTREPAIR_PROVIDER_ORDER=openrouter\n", encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    report, history = _diagnose(saved_analysis)
    assert report["advisor"]["fallback_reason"] == "no_eligible_provider"
    assert history == []


def test_transport_blocks_http_redirects(monkeypatch):
    calls = []

    def respond(_, req):
        calls.append(req.full_url)
        response = addinfourl(io.BytesIO(), {"Location": "https://elsewhere.invalid/"}, req.full_url, 302)
        response.msg = "Found"
        return response

    monkeypatch.setattr(http_transport, "open_request", REAL_OPEN_REQUEST)
    monkeypatch.setattr(http_transport.request.HTTPSHandler, "https_open", respond)
    req = http_transport.request.Request(GROQ_URL, data=b"{}", method="POST")
    req.add_unredirected_header("Authorization", "Bearer fixture")
    with pytest.raises(HTTPError, match="302"):
        http_transport.open_request(req, timeout=3)
    assert calls == [GROQ_URL]
