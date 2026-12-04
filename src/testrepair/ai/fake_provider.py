"""Deterministic provider for integration tests and offline demonstrations."""
from __future__ import annotations
import json
import time
from .provider import AIProvider, ProviderResponse

class FakeProvider(AIProvider):
    def __init__(self, responses: list[dict | str] | None = None, *, model_id: str = "fake-testrepair-v1"):
        self._responses = list(responses or [])
        self._index = 0
        self._model_id = model_id
        self.calls: list[str] = []

    @property
    def model_id(self) -> str:
        return self._model_id

    def generate(self, prompt: str, *, timeout: int = 60) -> ProviderResponse:
        started = time.perf_counter()
        self.calls.append(prompt)
        if self._index < len(self._responses):
            value = self._responses[self._index]
            self._index += 1
            raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        else:
            # Safe default: abstain when the scenario-specific facts are not known.
            scenario_id = "UNKNOWN"
            marker = "\nCONTEXT_JSON:\n"
            if marker in prompt:
                try:
                    context = json.loads(prompt.rsplit(marker, 1)[-1])
                    scenario_id = context.get("scenario_id", "UNKNOWN")
                except (json.JSONDecodeError, AttributeError):
                    pass
            raw = json.dumps({
                "schema_version": "1.0",
                "scenario_id": scenario_id,
                "diagnosis": "incertain",
                "justification": "Réponse simulée prudente : le fournisseur fictif ne déduit pas une réparation sans analyse dédiée.",
                "missing_information": ["Une réponse de référence propre au scénario est nécessaire."],
                "patch": None
            }, ensure_ascii=False)
        return ProviderResponse(raw, self.model_id, time.perf_counter() - started, None, None)
