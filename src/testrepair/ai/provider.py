"""Provider abstraction. Providers never receive evaluation labels."""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

@dataclass
class ProviderResponse:
    raw_text: str
    model_id: str
    duration_seconds: float
    token_usage: dict[str, int] | None = None
    cost: float | None = None

class AIProvider(ABC):
    @property
    @abstractmethod
    def model_id(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate(self, prompt: str, *, timeout: int = 60) -> ProviderResponse:
        """Return raw model output. Raise ProviderError on transport/provider failures."""
        raise NotImplementedError

class ProviderError(RuntimeError):
    """A provider call failed without exposing credentials."""
