
"""AI orchestration service compatible with typed and legacy APIs."""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any

from contracts.models import AnalysisRecord as PipelineRecord
from contracts.models import ModelSettings as PipelineSettings
from contracts.models import RepairContext as PipelineContext
from contracts.models import RepairProposal as PipelineProposal

from testrepair.ai.prompt_builder import build_prompt
from testrepair.ai.provider import AIProvider, ProviderError, ProviderResponse
from testrepair.ai.real_provider import OpenAICompatibleProvider
from testrepair.ai.response_parser import InvalidResponse, parse_proposal
from testrepair.pipeline.result_writer import write_json
from testrepair.redaction import SecretRedactor
from testrepair.contracts import (
    AnalysisRecord,
    ModelSettings,
    RepairContext,
    RepairProposal,
)


class AIService:
    def __init__(
        self,
        provider: Any,
        log_dir: str | Path | None = "results/prompt_logs",
        timeout: float = 60,
    ) -> None:
        self.provider = provider
        self.log_dir = Path(log_dir) if log_dir is not None else None
        self.timeout = timeout

    def analyze(
        self,
        context: RepairContext | dict[str, Any],
        settings: ModelSettings | str | None = None,
        *,
        prompt_variant: str | None = None,
    ) -> AnalysisRecord | dict[str, Any]:

        typed_call = isinstance(context, RepairContext)

        # Preserve the historical distinction between positional and
        # keyword usage of the legacy API.
        positional_legacy_call = (
            not typed_call
            and isinstance(settings, str)
            and prompt_variant is None
        )

        if typed_call:
            effective = (
                settings
                if isinstance(settings, ModelSettings)
                else ModelSettings()
            )
            context_dict = context.to_dict()
            variant = effective.prompt_variant
            timeout = effective.timeout_seconds
            log_dir = Path(effective.log_dir)
        else:
            context_dict = dict(context)

            if isinstance(settings, ModelSettings):
                variant = settings.prompt_variant
                timeout = settings.timeout_seconds
                log_dir = Path(settings.log_dir)
            else:
                variant = (
                    prompt_variant
                    or (settings if isinstance(settings, str) else "P1")
                )
                timeout = self.timeout
                log_dir = self.log_dir

        result = self._analyze_dict(
            context_dict,
            prompt_variant=variant,
            timeout=timeout,
            log_dir=log_dir,
        )

        if not typed_call:
            if result["technical_status"] == "analyzed" and not positional_legacy_call:
                result["technical_status"] = "success"
            return result

        proposal_data = result.get("proposal")
        proposal = None

        if proposal_data is not None:
            proposal = RepairProposal(
                schema_version=proposal_data["schema_version"],
                scenario_id=proposal_data["scenario_id"],
                diagnosis=proposal_data["diagnosis"],
                justification=proposal_data["justification"],
                missing_information=tuple(
                    proposal_data["missing_information"]
                ),
                patch=proposal_data["patch"],
            )

        typed_status = (
            "success"
            if result["technical_status"] == "analyzed"
            else result["technical_status"]
        )

        return AnalysisRecord(
            proposal=proposal,
            technical_status=typed_status,
            run_id=str(context_dict.get("run_id", "")),
            model_id=result.get("model_id", "unknown"),
            duration_seconds=float(result.get("duration_seconds", 0.0)),
            token_usage=result.get("token_usage"),
            cost=result.get("cost"),
            error=result.get("error"),
            metadata={
                "prompt_variant": variant,
                "attempt": context_dict.get("attempt", 1),
                "prompt_log_path": result.get("log_path"),
                "provider": result.get("provider_metadata"),
            },
        )

    def _analyze_dict(
        self,
        context: dict[str, Any],
        *,
        prompt_variant: str,
        timeout: float,
        log_dir: Path | None,
        prompt_override: str | None = None,
        generate: Callable[..., ProviderResponse] | None = None,
    ) -> dict[str, Any]:

        started = time.perf_counter()

        prompt = ""
        raw_text = ""
        parsed = None
        response = None
        error = None
        technical_status = "analyzed"
        retryable = None
        provider_metadata = None
        redact = getattr(self.provider, "redactor", None) or SecretRedactor(
            extra_secrets=(getattr(self.provider, "api_key", None),),
        )

        try:
            prompt_text = (
                build_prompt(context, variant=prompt_variant) if prompt_override is None else prompt_override
            )
            prompt = redact.text(prompt_text)

            response = (generate or self.provider.generate)(
                prompt,
                timeout=timeout,
            )

            provider_metadata = getattr(response, "metadata", None)
            generated = response.raw_text
            if isinstance(generated, str):
                raw_text = redact.text(generated)
            if reason := getattr(response, "invalid_reason", None):
                raise InvalidResponse(reason)
            if generated != raw_text:
                raise InvalidResponse("Réponse non textuelle, mal codée ou masquée.")
            parsed = parse_proposal(
                raw_text,
                expected_scenario_id=context.get("scenario_id"),
            )
            decoded_fields = (
                parsed["scenario_id"], parsed["justification"], parsed["patch"] or "",
                *parsed["missing_information"],
            )
            if any(redact.text(value) != value for value in decoded_fields):
                raw_text = "[REDACTED]"
                parsed = None
                raise InvalidResponse("Donnée sensible détectée dans la réponse.")
        except ProviderError as exc:
            error = redact.text(f"{type(exc).__name__}: {exc}")
            technical_status = exc.kind
            retryable = exc.retryable
            provider_metadata = exc.metadata
        except TimeoutError:
            error = "Délai fournisseur dépassé."
            technical_status = "timeout"
        except Exception as exc:
            parsed = None
            error = redact.text(f"{type(exc).__name__}: {exc}")
            technical_status = "invalid_response" if response is not None else "provider_error"
            if response is None:
                retryable = False

        duration = time.perf_counter() - started

        model_id = redact.text(getattr(
            response,
            "model_id",
            getattr(self.provider, "model_id", "unknown"),
        ))
        provider_metadata = redact.value(provider_metadata)

        token_usage = getattr(response, "token_usage", None)
        cost = getattr(response, "cost", None)

        run_id = str(context.get("run_id", "unknown-run"))
        attempt = context.get("attempt", 1)
        log_path = None
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)

            safe_run_id = re.sub(
                r"[^A-Za-z0-9_.-]+",
                "_",
                run_id,
            )[:100] or "run"

            safe_variant = prompt_variant if prompt_variant in {"P1", "P2"} else "invalid"
            safe_attempt = attempt if type(attempt) is int else 0
            log_path = log_dir / f"{safe_run_id}_{safe_variant}_attempt{safe_attempt}.json"

            log_payload = {
                "run_id": run_id,
                "scenario_id": context.get("scenario_id"),
                "prompt_variant": prompt_variant,
                "model_id": model_id,
                "attempt": attempt,
                "prompt": prompt,
                "raw_response": raw_text,
                "parsed_response": parsed,
                "technical_status": technical_status,
                "duration_seconds": duration,
                "token_usage": token_usage,
                "cost": cost,
                "error": error,
                "provider_metadata": provider_metadata,
            }
            write_json(log_path, redact.value(log_payload))

        return {
            "proposal": parsed,
            "technical_status": technical_status,
            "run_id": run_id,
            "model_id": model_id,
            "duration_seconds": duration,
            "token_usage": token_usage,
            "cost": cost,
            "error": error,
            "log_path": str(log_path) if log_path is not None else None,
            "prompt": prompt,
            "raw_response": raw_text,
            "retryable": retryable,
            "provider_metadata": provider_metadata,
        }


def analyze_with_provider(
    context: PipelineContext, settings: PipelineSettings, provider: AIProvider,
    *, prompt_override: str | None = None, generate: Callable[..., ProviderResponse] | None = None,
) -> PipelineRecord:
    # The pipeline stores this trace with its own attempt and result files.
    service = AIService(provider, log_dir=None, timeout=settings.timeout_seconds)
    data = service._analyze_dict(
        asdict(context), prompt_variant=settings.prompt_variant,
        timeout=settings.timeout_seconds, log_dir=None, prompt_override=prompt_override, generate=generate,
    )
    proposal = data["proposal"]
    if proposal is not None:
        proposal = PipelineProposal(
            **{**proposal, "missing_information": tuple(proposal["missing_information"])},
        )
    error_kind = data["technical_status"] if data["error"] else None
    return PipelineRecord(
        proposal=proposal,
        error=data["error"], error_kind=error_kind,
        prompt=data["prompt"], raw_response=data["raw_response"],
        duration_seconds=data["duration_seconds"], token_usage=data["token_usage"],
        cost=data["cost"], retryable=data["retryable"], provider_metadata=data["provider_metadata"],
    )


def analyze(
    context: PipelineContext, settings: PipelineSettings, *,
    format_prompt: str | None = None,
) -> PipelineRecord:
    """Run Part B's real provider through Part A's public contract."""
    try:
        provider = OpenAICompatibleProvider(
            model=None if settings.model_id == "configured-provider" else settings.model_id,
            temperature=settings.temperature,
            response_format="json_schema" if format_prompt is not None else None,
        )
    except ProviderError as exc:
        return PipelineRecord(error=str(exc), error_kind=exc.kind, retryable=False)
    generate = partial(provider.generate, allow_retries=False) if format_prompt is not None else None
    return analyze_with_provider(context, settings, provider, prompt_override=format_prompt, generate=generate)
