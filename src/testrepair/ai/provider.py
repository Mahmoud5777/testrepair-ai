"""Provider abstraction. Providers never receive evaluation labels."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_API_KEY = re.compile(r"\b(?:gsk_[A-Za-z0-9_-]{12,}|(?:sk|xai)-[A-Za-z0-9_-]{16,})")


def redact_secrets(text: str, api_key: str | None = None) -> str:
    text = _BEARER.sub("Bearer [REDACTED]", text)
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    return _API_KEY.sub("[REDACTED]", text).encode(
        "utf-8", errors="backslashreplace",
    ).decode("utf-8")

@dataclass
class ProviderResponse:
    raw_text: str
    model_id: str
    duration_seconds: float
    token_usage: dict[str, int] | None = None
    cost: float | None = None
    metadata: dict[str, Any] | None = None
    invalid_reason: str | None = None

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
    ):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable
        self.metadata = metadata
