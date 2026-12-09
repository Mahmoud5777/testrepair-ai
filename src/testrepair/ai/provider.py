"""Provider abstraction. Providers never receive evaluation labels."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

from testrepair.redaction import redact_secrets as redact_secrets

@dataclass
class ProviderResponse:
    raw_text: str
    model_id: str
    duration_seconds: float
    token_usage: dict[str, int] | None = None
    cost: float | None = None
    metadata: dict[str, Any] | None = None
    invalid_reason: str | None = None
    served_model_id: str | None = None

class AIProvider(ABC):
    @property
    @abstractmethod
    def model_id(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate(self, prompt: str, *, timeout: float = 60) -> ProviderResponse:
        """Return raw model output. Raise ProviderError on transport/provider failures."""
        raise NotImplementedError

class ProviderError(RuntimeError):
    """A provider call failed without exposing credentials."""

    def __init__(
        self, message: str, *,
        kind: Literal["provider_error", "timeout"] = "provider_error",
        retryable: bool | None = None,
        metadata: dict[str, Any] | None = None,
        reason: str | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable
        self.metadata = metadata
        self.reason = reason
