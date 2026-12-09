"""Free-tier and local diagnostic adapters."""

import json
import math
from abc import abstractmethod
from http.client import HTTPException
from time import perf_counter
from urllib import error, request

from . import http_transport
from .configuration import GROQ_BASE_URL, ProviderConfiguration
from .provider import AIProvider, ProviderError, ProviderResponse


_MAX_HTTP_BODY = 128 * 1024
_Completion = tuple[object, dict[str, int] | None, float | None, object]


def _error_body(data: bytes) -> dict:
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError):
        return {}
    details = payload.get("error") if isinstance(payload, dict) else None
    return details if isinstance(details, dict) else {}


def _http_error(code: int, details: dict) -> ProviderError:
    reason = http_transport.failure_reason(code, details)
    return ProviderError(
        "The provider rejected the request.",
        kind="timeout" if reason == "timeout" else "provider_error",
        reason=reason, metadata={"status_code": code}, retryable=False,
    )


def _post(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    req = request.Request(
        url, method="POST", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "TestRepair-AI"},
    )
    for name, value in headers.items():
        req.add_unredirected_header(name, value)
    try:
        with http_transport.open_request(req, timeout=timeout) as response:
            body = response.read(_MAX_HTTP_BODY + 1)
    except error.HTTPError as exc:
        try:
            details = _error_body(exc.read(_MAX_HTTP_BODY + 1))
        except (OSError, HTTPException):
            details = {}
        finally:
            exc.close()
        raise _http_error(exc.code, details) from None
    except (OSError, HTTPException, OverflowError, ValueError) as exc:
        cause = exc.reason if isinstance(exc, error.URLError) else exc
        if isinstance(cause, TimeoutError):
            raise ProviderError("The provider timed out.", kind="timeout", reason="timeout") from None
        raise ProviderError("Could not reach the provider.", reason="network_error") from None

    if len(body) > _MAX_HTTP_BODY:
        raise _invalid_response()
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise ProviderError(
            "The provider returned invalid JSON.", reason="invalid_json", metadata={"status_code": 200},
        ) from None
    if not isinstance(data, dict):
        raise _invalid_response()
    if isinstance(details := data.get("error"), dict):
        code = details.get("code")
        raise _http_error(code if type(code) is int and 400 <= code <= 599 else 200, details)
    return data


def _invalid_response() -> ProviderError:
    return ProviderError(
        "The provider did not return a complete text response.",
        reason="invalid_response", metadata={"status_code": 200},
    )


def _usage(data: object, input_field: str, output_field: str) -> dict[str, int] | None:
    if not isinstance(data, dict):
        return None
    counts = (
        ("prompt_tokens", data.get(input_field)),
        ("completion_tokens", data.get(output_field)),
    )
    return {name: count for name, count in counts if type(count) is int and 0 <= count < 2**63} or None


class _DiagnosticProvider(AIProvider):
    provider_name: str

    def __init__(self, configuration: ProviderConfiguration, *, model: str | None = None) -> None:
        self._model = configuration.model(self.provider_name, model)
        self._api_key = configuration.credentials(self.provider_name)

    @property
    def model_id(self) -> str:
        return self._model

    @abstractmethod
    def _complete(self, prompt: str, timeout: float) -> _Completion:
        raise NotImplementedError

    def generate(self, prompt: str, *, timeout: float = 60) -> ProviderResponse:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("AI timeout must be positive and finite.")
        started = perf_counter()
        text, usage, cost, reported_model = self._complete(prompt, timeout)
        duration = perf_counter() - started
        if duration >= timeout:
            raise ProviderError("The provider timed out.", kind="timeout", reason="timeout")
        if not isinstance(text, str) or not text.strip():
            raise _invalid_response()
        return ProviderResponse(
            text, self.model_id, duration, usage, cost, {"status_code": 200},
            served_model_id=reported_model if isinstance(reported_model, str) else None,
        )


class _ChatCompletionsProvider(_DiagnosticProvider):
    endpoint: str
    _options: dict

    def _complete(self, prompt: str, timeout: float) -> _Completion:
        data = _post(
            self.endpoint, {"Authorization": f"Bearer {self._api_key}"},
            {
                "model": self.model_id, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0, **self._options,
            },
            timeout,
        )
        try:
            choice = data["choices"][0]
            message = choice["message"]
            text = message["content"]
            if message.get("refusal") or choice.get("finish_reason") not in (None, "stop"):
                raise _invalid_response()
        except (AttributeError, KeyError, TypeError, IndexError):
            raise _invalid_response() from None
        usage = data.get("usage")
        cost = usage.get("cost") if isinstance(usage, dict) else None
        if cost is not None and (type(cost) not in (int, float) or cost != 0):
            raise ProviderError(
                "The provider returned an unexpected charge.",
                reason="unexpected_cost", metadata={"status_code": 200},
            )
        return text, _usage(usage, "prompt_tokens", "completion_tokens"), cost, data.get("model")


class GroqProvider(_ChatCompletionsProvider):
    provider_name = "groq"
    endpoint = GROQ_BASE_URL + "/chat/completions"
    _options = {"response_format": {"type": "json_object"}, "max_completion_tokens": 4096}


class OpenRouterProvider(_ChatCompletionsProvider):
    provider_name = "openrouter"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"
    _options = {
        "max_tokens": 4096,
        "provider": {"allow_fallbacks": False, "max_price": {"prompt": 0, "completion": 0, "request": 0}},
    }


class GeminiProvider(_DiagnosticProvider):
    provider_name = "gemini"

    def _complete(self, prompt: str, timeout: float) -> _Completion:
        data = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_id}:generateContent",
            {"x-goog-api-key": self._api_key},
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 4096},
            },
            timeout,
        )
        try:
            candidate = data["candidates"][0]
            parts = candidate["content"]["parts"]
            if candidate.get("finishReason") not in (None, "STOP") or not isinstance(parts, list):
                raise _invalid_response()
            text = "".join(part["text"] for part in parts if part.get("thought") is not True)
        except (KeyError, TypeError, IndexError, AttributeError):
            raise _invalid_response() from None
        return text, _usage(data.get("usageMetadata"), "promptTokenCount", "candidatesTokenCount"), None, data.get("modelVersion")


class OllamaProvider(_DiagnosticProvider):
    provider_name = "ollama"

    def __init__(self, configuration: ProviderConfiguration, *, model: str | None = None) -> None:
        self._model = configuration.model(self.provider_name, model)

    def _complete(self, prompt: str, timeout: float) -> _Completion:
        data = _post(
            "http://127.0.0.1:11434/api/chat", {},
            {"model": self.model_id, "messages": [{"role": "user", "content": prompt}],
             "stream": False, "format": "json", "options": {"temperature": 0, "num_predict": 4096}},
            timeout,
        )
        message = data.get("message")
        if data.get("error"):
            raise ProviderError("The local Ollama model is unavailable.", reason="provider_unavailable")
        if data.get("done") is not True or data.get("done_reason") not in (None, "stop") or not isinstance(message, dict):
            raise _invalid_response()
        return message.get("content"), _usage(data, "prompt_eval_count", "eval_count"), None, data.get("model")


PROVIDERS = {
    "groq": GroqProvider,
    "gemini": GeminiProvider,
    "openrouter": OpenRouterProvider,
    "ollama": OllamaProvider,
}
