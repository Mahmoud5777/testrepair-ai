
import io
import json
import urllib.error
from email.message import Message

import pytest

from testrepair.ai import real_provider
from testrepair.ai.provider import ProviderError
from testrepair.ai.response_parser import parse_proposal


VALID_PROPOSAL = {
    "schema_version": "1.0",
    "scenario_id": "S01",
    "diagnosis": "bug_probable",
    "justification": "Le stock observé diffère de l'exigence.",
    "missing_information": [],
    "patch": None,
}


@pytest.fixture(autouse=True)
def clean_generation_environment(monkeypatch):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.delenv("TESTREPAIR_MAX_COMPLETION_TOKENS", raising=False)
    monkeypatch.delenv("TESTREPAIR_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("TESTREPAIR_RESPONSE_FORMAT", raising=False)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.payload


def make_http_error(status, body, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(
        url="https://api.groq.com/openai/v1/chat/completions",
        code=status,
        msg="Provider error",
        hdrs=headers,
        fp=io.BytesIO(json.dumps(body).encode("utf-8")),
    )


def make_provider():
    return real_provider.OpenAICompatibleProvider(
        api_key="test-secret-key",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
    )


@pytest.fixture
def captured_payloads(monkeypatch):
    payloads = []

    def urlopen(request, timeout):
        payloads.append(json.loads(request.data))
        return FakeResponse({
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(VALID_PROPOSAL)}}],
        })

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    return payloads


def test_groq_uses_generation_defaults_and_preserves_valid_json(captured_payloads):
    response = make_provider().generate("Question")
    payload, = captured_payloads
    assert payload["max_completion_tokens"] == 4096
    assert payload["reasoning_effort"] == "low"
    assert response.invalid_reason is None
    assert parse_proposal(response.raw_text, expected_scenario_id="S01") == VALID_PROPOSAL


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_groq_uses_configured_generation_options(effort, monkeypatch, captured_payloads):
    monkeypatch.setenv("TESTREPAIR_MAX_COMPLETION_TOKENS", "3072")
    monkeypatch.setenv("TESTREPAIR_REASONING_EFFORT", effort)
    make_provider().generate("Question")
    payload, = captured_payloads
    assert payload["max_completion_tokens"] == 3072
    assert payload["reasoning_effort"] == effort


@pytest.mark.parametrize("endpoint", [
    "https://api.openai.com/v1",
    "https://api.groq.com.compatible.invalid/v1",
])
def test_legacy_client_refuses_other_endpoints(endpoint, monkeypatch, captured_payloads):
    monkeypatch.setenv("TESTREPAIR_MAX_COMPLETION_TOKENS", "3072")
    monkeypatch.setenv("TESTREPAIR_REASONING_EFFORT", "medium")
    with pytest.raises(ProviderError) as failure:
        real_provider.OpenAICompatibleProvider(
            api_key="test-secret-key", base_url=endpoint, model="openai/gpt-oss-20b",
        )
    assert failure.value.reason == "endpoint_not_allowed"
    assert captured_payloads == []


def test_other_groq_model_only_receives_completion_limit(monkeypatch, captured_payloads):
    monkeypatch.setenv("TESTREPAIR_REASONING_EFFORT", "high")
    provider = real_provider.OpenAICompatibleProvider(
        api_key="test-secret-key", base_url="https://api.groq.com/openai/v1",
        model="qwen/qwen3.8-27b",
    )
    provider.generate("Question")
    payload, = captured_payloads
    assert payload["max_completion_tokens"] == 4096
    assert "reasoning_effort" not in payload


@pytest.mark.parametrize("value", ["", "0", "-5", "4.5", "4_096", " 4096", "a"])
def test_groq_rejects_invalid_completion_limit(value, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_MAX_COMPLETION_TOKENS", value)
    with pytest.raises(ProviderError, match="TESTREPAIR_MAX_COMPLETION_TOKENS") as exc_info:
        make_provider()
    assert exc_info.value.retryable is False


@pytest.mark.parametrize("value", ["", "none", "max", "LOW"])
def test_gpt_oss_20b_rejects_unsupported_reasoning_effort(value, monkeypatch):
    monkeypatch.setenv("TESTREPAIR_REASONING_EFFORT", value)
    with pytest.raises(ProviderError, match="TESTREPAIR_REASONING_EFFORT") as exc_info:
        make_provider()
    assert exc_info.value.retryable is False


def test_groq_schema_error_retries_with_json_object(monkeypatch):
    provider = make_provider()
    requests = []

    def fake_urlopen(request, timeout):
        payload = json.loads(request.data.decode("utf-8"))
        requests.append(payload)

        if len(requests) == 1:
            raise make_http_error(
                400,
                {
                    "error": {
                        "message": (
                            "Failed to validate JSON. "
                            "Please adjust your prompt."
                        )
                    }
                },
            )

        return FakeResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "schema_version": "1.0",
                                    "scenario_id": "S04",
                                    "diagnosis": "test_obsolete",
                                    "justification": "Import path is outdated.",
                                    "missing_information": [],
                                    "patch": None,
                                }
                            )
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                },
            }
        )

    monkeypatch.setattr(
        real_provider.http_transport,
        "open_request",
        fake_urlopen,
    )

    response = provider.generate("Analyse le scénario S04.")

    assert len(requests) == 2
    assert requests[0]["response_format"]["type"] == "json_schema"
    assert requests[1]["response_format"] == {"type": "json_object"}
    assert response is not None


def test_non_schema_http_error_does_not_retry(monkeypatch):
    provider = make_provider()
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        raise make_http_error(
            401,
            {
                "error": {
                    "message": "Invalid API key"
                }
            },
        )

    monkeypatch.setattr(
        real_provider.http_transport,
        "open_request",
        fake_urlopen,
    )

    with pytest.raises(ProviderError, match="401"):
        provider.generate("Test prompt")

    assert len(calls) == 1


def test_http_error_redacts_api_key(monkeypatch):
    provider = make_provider()

    error = make_http_error(
        400,
        {
            "error": {
                "message": "Authentication failed: test-secret-key",
                "failed_generation": "Bearer test-secret-key",
            }
        },
    )

    def urlopen(*args, **kwargs):
        raise error

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    with pytest.raises(ProviderError) as exc_info:
        provider.generate("Prompt")

    assert "test-secret-key" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
    assert "test-secret-key" not in json.dumps(exc_info.value.metadata)


def test_format_fallback_omits_field_only_after_specific_errors(monkeypatch):
    payloads = []
    errors = iter([
        make_http_error(400, {"error": {"code": "json_validate_failed"}}),
        make_http_error(400, {"error": {"message": "json_object is not supported"}}),
    ])

    def urlopen(request, timeout):
        payloads.append(json.loads(request.data))
        if exc := next(errors, None):
            raise exc
        return FakeResponse({"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    response = make_provider().generate("Question")

    assert [row.get("response_format", {}).get("type") for row in payloads] == [
        "json_schema", "json_object", None,
    ]
    assert all(row["max_completion_tokens"] == 4096 for row in payloads)
    assert all(row["reasoning_effort"] == "low" for row in payloads)
    assert [row["status_code"] for row in response.metadata["requests"]] == [400, 400, 200]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_unrelated_client_error_is_final(status, monkeypatch):
    calls = []

    def urlopen(request, timeout):
        calls.append(request)
        raise make_http_error(status, {"error": {"message": "Invalid temperature"}})

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    with pytest.raises(ProviderError) as exc_info:
        make_provider().generate("Question")
    assert exc_info.value.metadata["status_code"] == status
    assert exc_info.value.retryable is False
    assert len(calls) == 1


@pytest.mark.parametrize("status", [429, 500])
def test_retry_after_without_switching_format(status, monkeypatch):
    calls, waits = [], []

    def urlopen(request, timeout):
        calls.append(json.loads(request.data)["response_format"]["type"])
        raise make_http_error(status, {}, retry_after="2")

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    monkeypatch.setattr(real_provider.time, "sleep", waits.append)
    with pytest.raises(ProviderError):
        make_provider().generate("Question")
    assert calls == ["json_schema", "json_schema"]
    assert waits == [2]


def test_http_date_and_rate_limit_beyond_budget(monkeypatch):
    from email.utils import formatdate

    monkeypatch.setattr(real_provider.time, "time", lambda: 200.0)
    assert real_provider._retry_delay(formatdate(210, usegmt=True)) == 10
    assert real_provider._retry_delay(None, "Please try again in 1m2.5s.") == 62.5
    calls = []

    def urlopen(request, timeout):
        calls.append(request)
        raise make_http_error(429, {}, retry_after="120")

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    with pytest.raises(ProviderError) as exc_info:
        make_provider().generate("Question", timeout=5)
    assert len(calls) == 1
    assert exc_info.value.metadata["requests"][-1]["retry_after_seconds"] == 120


@pytest.mark.parametrize("content", ["{", json.dumps(VALID_PROPOSAL)], ids=["partial", "parseable"])
def test_truncation_keeps_response_and_usage_without_retry(content, monkeypatch):
    def urlopen(request, timeout):
        return FakeResponse({
            "choices": [{"finish_reason": "length", "message": {"content": content}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 4},
        })

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    response = make_provider().generate("Question")
    assert response.raw_text == content
    assert response.metadata["finish_reason"] == "length"
    assert "tronquée" in response.invalid_reason
    assert response.token_usage["total_tokens"] == 15
    assert len(response.metadata["requests"]) == 1
