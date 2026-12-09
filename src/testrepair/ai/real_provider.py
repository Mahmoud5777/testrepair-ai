"""OpenAI-compatible Chat Completions over the standard library."""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib import error, request

from testrepair.redaction import SecretRedactor

from . import http_transport
from .configuration import DEFAULT_MODELS, GROQ_BASE_URL, ProviderConfiguration
from .provider import AIProvider, ProviderError, ProviderResponse
from .response_parser import proposal_json_schema

_FORMATS = ("json_schema", "json_object", "none")
_GROQ_GPT_OSS_20B = DEFAULT_MODELS["groq"]
_GROQ_STRICT_MODELS = {_GROQ_GPT_OSS_20B, "openai/gpt-oss-120b"}
_TRANSIENT_HTTP = {429, 500, 502, 503, 504}
_FORMAT_CODES = {"json_validate_failed", "json_generation_failed"}
_MAX_RETRY_WAIT = 15
_GENERATION_ERROR = re.compile(
    r"failed to (?:validate|generate) json|does not match the expected schema", re.I,
)
_FORMAT_FEATURE = re.compile(r"response_format|json_schema|json_object|structured outputs?", re.I)
_UNSUPPORTED_FEATURE = re.compile(
    r"not (?:supported|available|permitted|allowed)|unsupported|does not support|"
    r"unknown (?:parameter|field)|unrecognized (?:parameter|field)", re.I,
)
_GROQ_RETRY_IN = re.compile(r"try again in ((?:\d+(?:\.\d+)?\s*(?:ms|s|m|h)\s*)+)", re.I)
_UNITS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}


def _groq_generation_options(model: str) -> dict[str, int | str]:
    configured_limit = os.getenv("TESTREPAIR_MAX_COMPLETION_TOKENS", "4096")
    try:
        limit = int(configured_limit) if configured_limit.isascii() and configured_limit.isdecimal() else 0
    except ValueError:
        limit = 0
    if limit <= 0:
        raise ProviderError(
            "TESTREPAIR_MAX_COMPLETION_TOKENS doit être un entier strictement positif.",
            retryable=False,
        )

    options: dict[str, int | str] = {"max_completion_tokens": limit}
    if model == _GROQ_GPT_OSS_20B:
        effort = os.getenv("TESTREPAIR_REASONING_EFFORT", "low")
        if effort not in {"low", "medium", "high"}:
            raise ProviderError(
                "TESTREPAIR_REASONING_EFFORT doit valoir low, medium ou high pour GPT-OSS 20B sur Groq.",
                retryable=False,
            )
        options["reasoning_effort"] = effort
    return options


def _response_format(mode: str) -> dict | None:
    if mode == "none":
        return None
    if mode == "json_object":
        return {"type": "json_object"}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "testrepair_result",
            "strict": True,
            "schema": proposal_json_schema(),
        },
    }


def _retry_delay(header: str | None, groq_message: str = "") -> float | None:
    if header:
        try:
            seconds = float(header)
            if math.isfinite(seconds) and seconds >= 0:
                return seconds
        except (ValueError, OverflowError):
            try:
                date = parsedate_to_datetime(header)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                return max(0.0, date.timestamp() - time.time())
            except (ValueError, TypeError, OverflowError, OSError):
                pass
    if match := _GROQ_RETRY_IN.search(groq_message):
        seconds = sum(
            float(value) * _UNITS[unit.lower()]
            for value, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", match[1], re.I)
        )
        if math.isfinite(seconds):
            return seconds
    return None


def _format_failure(details: dict) -> bool:
    message = details["message"]
    return (
        details.get("provider_code") in _FORMAT_CODES
        or bool(_GENERATION_ERROR.search(message))
        or bool(
            (details.get("parameter") == "response_format" or _FORMAT_FEATURE.search(message))
            and _UNSUPPORTED_FEATURE.search(message)
        )
    )


class OpenAICompatibleProvider(AIProvider):
    """The historical benchmark client for Groq's free-tier Chat Completions."""

    provider_name = "groq"

    def __init__(
        self, *, api_key: str | None = None, model: str | None = None,
        base_url: str | None = None, temperature: float = 0.0,
        response_format: str | None = None,
    ):
        if (base_url or os.getenv("TESTREPAIR_BASE_URL") or GROQ_BASE_URL).rstrip("/") != GROQ_BASE_URL:
            raise ProviderError(
                "Le benchmark IA utilise le point d’accès Groq officiel.",
                reason="endpoint_not_allowed", retryable=False,
            )
        configuration = ProviderConfiguration()
        self._model = configuration.model("groq", model, legacy=True)
        self.api_key = configuration.credentials("groq", legacy=True, explicit_key=api_key)
        self.redactor = SecretRedactor(extra_secrets=(*configuration.secrets, self.api_key))

        mode = (response_format or os.getenv("TESTREPAIR_RESPONSE_FORMAT") or "auto").strip().lower()
        if mode not in {"auto", *_FORMATS}:
            raise ProviderError("TESTREPAIR_RESPONSE_FORMAT invalide.", retryable=False)
        if mode == "auto":
            mode = "json_schema" if self._model in _GROQ_STRICT_MODELS else "json_object"
        self._formats = _FORMATS[_FORMATS.index(mode):]
        self._generation_options = _groq_generation_options(self._model)
        self.temperature = temperature

    @property
    def model_id(self) -> str:
        return self._model

    def _send(self, prompt: str, mode: str, timeout: float) -> bytes:
        payload = {
            "model": self._model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": "Réponds uniquement avec l’objet JSON demandé."},
                {"role": "user", "content": prompt},
            ],
            **self._generation_options,
        }
        if mode != "none":
            payload["response_format"] = _response_format(mode)
        req = request.Request(
            GROQ_BASE_URL + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "User-Agent": "TestRepair-AI"},
            method="POST",
        )
        # urllib copies regular headers when following redirects.
        req.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        with http_transport.open_request(req, timeout=timeout) as response:
            return response.read()

    def _http_details(self, exc: error.HTTPError) -> dict:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except (OSError, HTTPException):
            pass
        finally:
            exc.close()
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = {}
        data = data if isinstance(data, dict) else {}
        details = data.get("error")
        details = details if isinstance(details, dict) else {}
        nested_message = details.get("message")
        raw_message = nested_message if isinstance(nested_message, str) else body
        message = self.redactor.text(raw_message)
        headers = exc.headers
        retry_after = _retry_delay(
            headers.get("Retry-After") if headers else None,
            message if exc.code == 429 else "",
        )
        info = {
            "status_code": exc.code, "message": message[:1000],
            "failure_reason": http_transport.failure_reason(exc.code, details),
        }
        for key in ("code", "param", "failed_generation"):
            value = details.get(key) or data.get(key)
            if isinstance(value, str) and value:
                name = {"code": "provider_code", "param": "parameter"}.get(key, key)
                limit = 24000 if key == "failed_generation" else 120
                info[name] = self.redactor.text(value)[:limit]
        if headers and (request_id := headers.get("x-request-id")):
            info["request_id"] = self.redactor.text(request_id)[:120]
        if retry_after is not None:
            info["retry_after_seconds"] = retry_after
        return info

    def _decode(self, body: bytes, started: float, attempts: list[dict]) -> ProviderResponse:
        metadata = {"provider": self.provider_name, "model": self.model_id, "requests": attempts}
        duration = time.perf_counter() - started
        try:
            data = json.loads(body)
            choice = data["choices"][0]
            message = choice["message"]
            if not isinstance(choice, dict) or not isinstance(message, dict):
                raise TypeError
        except (UnicodeError, ValueError, KeyError, IndexError, TypeError, RecursionError):
            return ProviderResponse(
                self.redactor.text(body.decode("utf-8", errors="replace"))[:24000],
                self.model_id, duration, metadata=metadata,
                invalid_reason="Enveloppe Chat Completions invalide.",
            )

        content = message.get("content")
        finish = choice.get("finish_reason")
        if isinstance(finish, str):
            metadata["finish_reason"] = self.redactor.text(finish)[:80]
        if isinstance(data.get("model"), str):
            metadata["response_model"] = self.redactor.text(data["model"])[:120]
        invalid = None
        if finish == "length":
            invalid = "Réponse tronquée par la limite de génération."
        elif message.get("refusal") or finish == "content_filter":
            invalid = "Génération refusée ou filtrée par le fournisseur."
        elif finish not in (None, "stop") or not isinstance(content, str) or not content.strip():
            invalid = "Le fournisseur n'a pas retourné de réponse textuelle complète."

        usage = data.get("usage")
        tokens = {}
        cost = None
        if isinstance(usage, dict):
            tokens = {
                key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                if type(usage.get(key)) is int and usage[key] >= 0
            }
            if "total_tokens" not in tokens and {"prompt_tokens", "completion_tokens"} <= tokens.keys():
                tokens["total_tokens"] = tokens["prompt_tokens"] + tokens["completion_tokens"]
            value = usage.get("cost")
            if type(value) in (float, int) and 0 <= value <= 1e12:
                cost = float(value)
        return ProviderResponse(
            content if isinstance(content, str) else "", self.model_id, duration,
            tokens or None, cost, metadata, invalid,
        )

    def generate(
        self, prompt: str, *, timeout: float = 60, allow_retries: bool = True,
    ) -> ProviderResponse:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ProviderError("Délai fournisseur invalide.", retryable=False)
        started = time.perf_counter()
        attempts: list[dict] = []
        metadata = {"provider": self.provider_name, "model": self.model_id, "requests": attempts}
        mode_index = 0
        retried = False
        while True:
            remaining = timeout if not attempts else timeout - (time.perf_counter() - started)
            if remaining <= 0:
                raise ProviderError(
                    "Délai fournisseur dépassé.", kind="timeout", retryable=False,
                    metadata=metadata,
                )
            mode = self._formats[mode_index]
            request_started = time.perf_counter()
            try:
                body = self._send(prompt, mode, remaining)
            except error.HTTPError as exc:
                details = self._http_details(exc)
                details["duration_seconds"] = time.perf_counter() - request_started
                attempts.append({"format": mode, **details})
                if (
                    allow_retries and exc.code == 400
                    and mode_index + 1 < len(self._formats) and _format_failure(details)
                ):
                    attempts[-1]["failure_reason"] = "format_error"
                    mode_index += 1
                    continue
                delay = details.get("retry_after_seconds", 1.0)
                remaining = timeout - (time.perf_counter() - started)
                if (
                    allow_retries and not retried and exc.code in _TRANSIENT_HTTP
                    and details["failure_reason"] not in {"quota_exhausted", "authentication_error"}
                    and delay <= _MAX_RETRY_WAIT and delay < remaining
                ):
                    retried = True
                    time.sleep(delay)
                    continue
                diagnostic = details["message"] or "réponse sans détail"
                raise ProviderError(
                    f"Erreur HTTP fournisseur ({exc.code}) : {diagnostic}",
                    reason=details["failure_reason"], retryable=False,
                    metadata=metadata | {"status_code": exc.code},
                ) from None
            except (OSError, HTTPException, ValueError) as exc:
                reason = exc.reason if isinstance(exc, error.URLError) else exc
                is_timeout = isinstance(reason, TimeoutError)
                code = "timeout" if is_timeout else "network_error"
                attempts.append({
                    "format": mode, "transport_error": type(reason).__name__, "failure_reason": code,
                    "duration_seconds": time.perf_counter() - request_started,
                })
                raise ProviderError(
                    "Délai fournisseur dépassé." if is_timeout else
                    f"Erreur de transport fournisseur ({type(reason).__name__}).",
                    kind="timeout" if is_timeout else "provider_error", reason=code, retryable=False,
                    metadata=metadata,
                ) from None

            attempts.append({
                "format": mode, "status_code": 200, "duration_seconds": time.perf_counter() - request_started,
            })
            if time.perf_counter() - started >= timeout:
                attempts[-1]["failure_reason"] = "timeout"
                raise ProviderError(
                    "Délai fournisseur dépassé.", kind="timeout", retryable=False,
                    metadata=metadata,
                )
            return self._decode(body, started, attempts)
