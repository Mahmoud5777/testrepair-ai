"""Request a choice among local hypotheses using anonymous, structured evidence."""

import json
import math
import re
from dataclasses import dataclass, field, replace
from importlib.resources import files
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testrepair.ai.configuration import ProviderConfiguration
from testrepair.ai.free_providers import PROVIDERS
from testrepair.ai.provider import AIProvider, ProviderError, ProviderResponse
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.control import checkpoint
from testrepair.redaction import SecretRedactor

from .diagnostic_contract import Confidence, Identifier

_MAX_CASES = 12
_MAX_RESPONSE = 32 * 1024
_LEVELS = ("low", "medium", "high")
_RESPONSE_ERRORS = {"invalid_json", "invalid_response", "unexpected_cost"}
_CALL_ERRORS = _RESPONSE_ERRORS | {
    "authentication_error", "quota_exhausted", "rate_limit", "timeout", "provider_unavailable",
    "network_error", "redirect_blocked", "http_error",
}
PROMPT_VERSION = "python-diagnosis/3"
_MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:/~-]{0,149}")


class _RankedDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    case: Identifier
    hypothesis: Identifier
    evidence: list[Identifier] = Field(min_length=1, max_length=6)
    confidence: Confidence
    alternatives: list[Identifier] = Field(max_length=3)


class _Abstention(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    case: Identifier
    category: Literal["uncertain"]
    evidence: list[Identifier] = Field(max_length=6)


class _BusinessDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    case: Identifier
    category: Literal["bug_probable", "test_obsolete"]
    evidence: list[Identifier] = Field(min_length=1, max_length=8)
    confidence: Confidence


class _AdvisorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decisions: Annotated[list[_RankedDecision | _Abstention | _BusinessDecision], Field(min_length=1, max_length=_MAX_CASES)]


_INSTRUCTION = (
    files("testrepair.ai").joinpath("prompts", "diagnosis_v3.txt").read_text(encoding="utf-8")
    + json.dumps(_AdvisorResponse.model_json_schema(), ensure_ascii=True, separators=(",", ":"))
    + "\n"
)


@dataclass(frozen=True)
class Advice:
    decisions: dict[str, dict]
    status: str
    provider: str | None = None
    model: str | None = None
    fallback_reason: str | None = None
    skipped_providers: dict[str, str] = field(default_factory=dict)
    attempts: tuple[dict, ...] = ()
    served_model: str | None = None


def _unique_fields(pairs: list[tuple]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON fields.")
    return fields


def _invalid_constant(_value: str) -> None:
    raise ValueError("Invalid JSON constant.")


def _capped_confidence(requested: Confidence, ceiling: Confidence) -> Confidence:
    return _LEVELS[min(_LEVELS.index(requested), _LEVELS.index(ceiling))]


def _parse_responses(raw: str, requested: list[dict]) -> tuple[dict[str, dict], str | None]:
    if not isinstance(raw, str) or len(raw) > _MAX_RESPONSE:
        return {}, "invalid_response"
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_fields, parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        return {}, "invalid_json"
    try:
        decisions = _AdvisorResponse.model_validate(payload).decisions
    except (ValidationError, RecursionError):
        return {}, "schema_validation_failed"
    expected = {case["case"]: case for case in requested}
    parsed = {}
    for decision in decisions:
        case_id = decision.case
        if case_id not in expected or case_id in parsed:
            return {}, "schema_validation_failed"
        case = expected[case_id]
        evidence = list(dict.fromkeys(decision.evidence))
        allowed_evidence = {item["id"] for item in case["evidence"]}
        if isinstance(decision, _Abstention):
            if not set(evidence) <= allowed_evidence:
                return {}, "schema_validation_failed"
            parsed[case_id] = {"category": decision.category, "evidence": evidence}
            continue
        if isinstance(decision, _BusinessDecision):
            candidate = case.get("business_candidate")
            if (
                not candidate or decision.category != candidate["category"]
                or not set(candidate["required_evidence"]) <= set(evidence) <= allowed_evidence
            ):
                return {}, "schema_validation_failed"
            parsed[case_id] = {
                "category": decision.category, "evidence": evidence,
                "confidence": _capped_confidence(decision.confidence, candidate["confidence_ceiling"]),
            }
            continue
        choices = {choice["id"]: choice for choice in case["hypotheses"]}
        chosen = decision.hypothesis
        if (
            chosen not in choices
            or not set(evidence) <= set(choices[chosen]["evidence"])
            or not set(decision.alternatives) <= (choices.keys() - {chosen})
        ):
            return {}, "schema_validation_failed"
        ceiling = choices[chosen]["confidence_ceiling"]
        parsed[case_id] = {
            "hypothesis": chosen, "evidence": evidence,
            "confidence": _capped_confidence(decision.confidence, ceiling),
            "alternatives": list(dict.fromkeys(decision.alternatives)),
        }
    return parsed, None


def _provider_name(provider: AIProvider) -> str:
    return getattr(provider, "provider_name", None) or type(provider).__name__


def _usage(response: ProviderResponse | None) -> dict:
    if response is None:
        return {}
    tokens = response.token_usage or {}
    return {
        "input_tokens": tokens.get("prompt_tokens"), "output_tokens": tokens.get("completion_tokens"),
        "cost": response.cost,
    }


def _attempt(
    store: AnalysisStore, analysis_id: str, backend: AIProvider, prompt: str,
    requested: list[dict], case_count: int, timeout: float, attempt: int, redact: SecretRedactor,
) -> Advice:
    started = perf_counter()
    response = None
    decisions = {}
    metadata = {}
    try:
        response = backend.generate(prompt, timeout=timeout)
        metadata = response.metadata or {}
        if response.invalid_reason is not None:
            reason = "invalid_response"
        else:
            decisions, reason = _parse_responses(response.raw_text, requested)
        if reason is not None:
            status = "invalid_response"
        elif len(decisions) == case_count:
            status = "accepted"
        else:
            status = "partial"
            reason = "partial_response" if len(decisions) < len(requested) else "case_limit"
    except ProviderError as exc:
        metadata = exc.metadata or {}
        reason = exc.reason if exc.reason in _CALL_ERRORS else "provider_unavailable"
        if exc.kind == "timeout":
            status = reason = "timeout"
        else:
            status = "invalid_response" if reason in _RESPONSE_ERRORS else "unavailable"
    except TimeoutError:
        status = reason = "timeout"
    except (OSError, RuntimeError, ValueError):
        status, reason = "unavailable", "provider_unavailable"
    duration = perf_counter() - started
    provider_name = redact.text(_provider_name(backend))
    model_name = redact.text(backend.model_id)
    reported = response.served_model_id if response is not None else None
    served_model = reported if isinstance(reported, str) and _MODEL_ID.fullmatch(reported) and redact.text(reported) == reported else None
    details = {
        "sent_cases": len(requested), "accepted_cases": len(decisions), "fallback_reason": reason,
        "abstained_cases": sum(item.get("category") == "uncertain" for item in decisions.values()),
        "prompt_version": PROMPT_VERSION, "requested_model": model_name, "served_model": served_model,
    }
    if type(code := metadata.get("status_code")) is int and 100 <= code <= 599:
        details["status_code"] = code
    usage = _usage(response)
    call_id = store.record_llm_call(
        analysis_id, task="root_cause_diagnostic", provider=provider_name, model=model_name,
        status=status, duration_seconds=duration, attempt=attempt, details=details, **usage,
    )
    return Advice(
        decisions, status, provider_name, model_name, reason, served_model=served_model,
        attempts=({"call_id": call_id, "provider": provider_name, "attempt": attempt, "status": status,
                   "duration_seconds": duration, **details, **usage},),
    )


def ask_advisor(
    store: AnalysisStore, analysis_id: str, cases: list[dict], *,
    provider: AIProvider | None, model: str | None, timeout: float, retries: int = 0, failover: str = "sequential",
    active_provider: str | None = None,
) -> Advice:
    if not cases:
        return Advice({}, "no_failures")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("AI timeout must be positive and finite.")
    requested = cases[:_MAX_CASES]
    prompt = _INSTRUCTION + json.dumps({"cases": requested}, ensure_ascii=True, separators=(",", ":"))
    if provider is not None:
        redact = SecretRedactor(extra_secrets=(getattr(provider, "api_key", None),))
        return _attempt(store, analysis_id, provider, prompt, requested, len(cases), timeout, 1, redact)
    try:
        configuration = ProviderConfiguration()
        order = configuration.order
    except ProviderError as exc:
        return Advice({}, "unavailable", fallback_reason=exc.reason)

    if active_provider is not None:
        if active_provider not in order:
            return Advice({}, "unavailable", fallback_reason="provider_disabled")
        order = (active_provider,)

    redact = SecretRedactor(extra_secrets=configuration.secrets)
    skipped = {}
    last = Advice({}, "unavailable", fallback_reason="no_eligible_provider")
    attempt = 0
    attempts = []
    if failover == "first":
        order = order[:1]
    for position, name in enumerate(order):
        try:
            backend = PROVIDERS[name](configuration, model=model if position == 0 else None)
        except ProviderError as exc:
            skipped[name] = exc.reason
            continue
        for _ in range(retries + 1):
            checkpoint()
            attempt += 1
            last = _attempt(store, analysis_id, backend, prompt, requested, len(cases), timeout, attempt, redact)
            attempts.extend(last.attempts)
            if last.fallback_reason not in {"timeout", "network_error", "provider_unavailable"}:
                break
        if last.decisions:
            break
    return replace(last, skipped_providers=skipped, attempts=tuple(attempts))
