"""OpenAI-compatible Chat Completions provider using the Python standard library."""
from __future__ import annotations
import json
import os
import time
import urllib.request
import urllib.error
from .provider import AIProvider, ProviderResponse, ProviderError

class OpenAICompatibleProvider(AIProvider):
    def __init__(self, *, api_key: str | None = None, model: str | None = None,
                 base_url: str | None = None, temperature: float = 0.0):
        self.api_key = api_key or os.getenv("TESTREPAIR_API_KEY")
        self._model = model or os.getenv("TESTREPAIR_MODEL", "gpt-4o-mini")
        self.base_url = (base_url or os.getenv("TESTREPAIR_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.temperature = temperature
        if not self.api_key:
            raise ProviderError("Clé API absente : définir TESTREPAIR_API_KEY dans l'environnement.")

    @property
    def model_id(self) -> str:
        return self._model

    def generate(self, prompt: str, *, timeout: int = 60) -> ProviderResponse:
        payload = {
            "model": self._model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": "Tu es un assistant d'analyse de tests logiciels. Réponds uniquement avec un objet JSON conforme au contrat demandé."},
                {"role": "user", "content": prompt}
            ],
            "response_format": {"type": "json_object"}
        }
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST"
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            raw = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            tokens = {
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
                "total_tokens": int(usage.get("total_tokens", 0))
            } if usage else None
            return ProviderResponse(raw, self._model, time.perf_counter() - started, tokens, None)
        except urllib.error.HTTPError as exc:
            # Do not include request headers or API key in the error.
            raise ProviderError(f"Erreur HTTP fournisseur ({exc.code})") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError("Délai du fournisseur dépassé") from None
            raise ProviderError(f"Échec fournisseur : {type(exc.reason).__name__}") from None
        except (KeyError, ValueError) as exc:
            raise ProviderError(f"Échec fournisseur : {type(exc).__name__}: {exc}") from None
