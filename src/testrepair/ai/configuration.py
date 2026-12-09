"""Local configuration and the free-tier policy for outbound model requests."""

import os
import re
from collections.abc import Iterable
from pathlib import Path

from .provider import ProviderError
from testrepair.local_config import checked_file, config_directory, write_private_file
from testrepair.redaction import SecretRedactor


GROQ_BASE_URL = "https://api.groq.com/openai/v1"
ACTIVE_PROVIDER = "groq"
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-20b",
    "gemini": "gemini-3.1-flash-lite",
    "openrouter": "google/gemma-4-31b-it:free",
}
_FREE_MODELS = {
    "groq": {DEFAULT_MODELS["groq"], "openai/gpt-oss-120b", "qwen/qwen3.8-27b"},
    "gemini": {DEFAULT_MODELS["gemini"], "gemini-2.5-flash-lite", "gemini-3-flash-preview"},
}
_OPENROUTER_FREE_MODEL = re.compile(r"[a-z0-9~][a-z0-9._~-]*/[a-z0-9][a-z0-9._-]*:free")
_OLLAMA_MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*(?:/[a-zA-Z0-9][a-zA-Z0-9_.-]*)?(:[a-zA-Z0-9_.-]+)?")
_KEY_NAMES = {name: f"{name.upper()}_API_KEY" for name in DEFAULT_MODELS}
_MODEL_NAMES = {name: f"TESTREPAIR_{name.upper()}_MODEL" for name in (*DEFAULT_MODELS, "ollama")}
_PLAN_NAMES = {name: f"TESTREPAIR_{name.upper()}_FREE_TIER_CONFIRMED" for name in _FREE_MODELS}
_ORDER_NAME = "TESTREPAIR_PROVIDER_ORDER"
_LEGACY_KEY = "TESTREPAIR_API_KEY"
_LOCAL_FIELDS = {
    _ORDER_NAME, _LEGACY_KEY, "TESTREPAIR_MODEL", *_KEY_NAMES.values(), *_MODEL_NAMES.values(), *_PLAN_NAMES.values(),
}
_MAX_CONFIG_SIZE = 16 * 1024


def _read_local_env() -> dict[str, str]:
    """Read only the per-user file. Values are literals and never enter os.environ."""
    try:
        path = config_directory() / ".env.providers"
        checked_file(path)
        with path.open(encoding="utf-8-sig") as file:
            content = file.read(_MAX_CONFIG_SIZE + 1)
        if len(content) > _MAX_CONFIG_SIZE:
            raise ValueError
        values = {}
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, separator, value = line.partition("=")
            name, value = name.strip(), value.strip()
            if not separator or name not in _LOCAL_FIELDS or name in values:
                raise ValueError
            if value.startswith(('"', "'")):
                if len(value) < 2 or value[-1] != value[0]:
                    raise ValueError
                value = value[1:-1]
            values[name] = value
        return values
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RuntimeError):
        raise ProviderError(
            "Cannot load the private provider configuration.",
            reason="invalid_local_configuration", retryable=False,
        ) from None


class ProviderConfiguration:
    def __init__(self, *, local: dict[str, str] | None = None) -> None:
        self._local = _read_local_env() if local is None else local
        self._environment = {name: os.environ[name] for name in _LOCAL_FIELDS if name in os.environ}
        self._values = self._local | self._environment

    @property
    def order(self) -> tuple[str, ...]:
        setting = self._values.get(_ORDER_NAME)
        if setting is None:
            return tuple(DEFAULT_MODELS)
        names = tuple(part.strip().lower() for part in setting.split(",")) if setting.strip() else ()
        if len(set(names)) != len(names) or any(name not in _MODEL_NAMES for name in names):
            raise ProviderError("Invalid TESTREPAIR_PROVIDER_ORDER.", reason="invalid_provider_order", retryable=False)
        return names

    @property
    def secrets(self) -> tuple[str, ...]:
        names = (*_KEY_NAMES.values(), _LEGACY_KEY)
        return tuple(values[name] for values in (self._local, self._environment) for name in names if values.get(name))

    def model(self, name: str, override: str | None = None, *, legacy: bool = False) -> str:
        configured = self._values.get(_MODEL_NAMES[name])
        if name == "ollama":
            model = (override or configured or "").strip()
            if (
                len(model) > 150 or not _OLLAMA_MODEL.fullmatch(model)
                or "cloud" in re.split(r"[:._/-]", model.lower())
                or SecretRedactor(extra_secrets=self.secrets).text(model) != model
            ):
                raise ProviderError("Select an installed local Ollama model.", reason="invalid_local_model")
            return model
        if legacy:
            configured = configured or self._values.get("TESTREPAIR_MODEL")
        model = (override or configured or DEFAULT_MODELS[name]).strip()
        allowed = (
            model in _FREE_MODELS[name] if name in _FREE_MODELS
            else len(model) <= 150 and _OPENROUTER_FREE_MODEL.fullmatch(model)
        )
        if not allowed or SecretRedactor(extra_secrets=self.secrets).text(model) != model:
            raise ProviderError(
                "The selected model is outside the free-tier policy.",
                reason="model_not_free", retryable=False,
            )
        return model

    def credentials(self, name: str, *, legacy: bool = False, explicit_key: str | None = None) -> str:
        if name not in self.order:
            raise ProviderError("This provider is disabled.", reason="provider_disabled", retryable=False)
        key_names = (_KEY_NAMES[name], _LEGACY_KEY) if legacy else (_KEY_NAMES[name],)
        # An environment key override must have an environment confirmation.
        use_environment = explicit_key is not None or any(key in self._environment for key in key_names)
        values = self._environment if use_environment else self._local
        api_key = explicit_key if explicit_key is not None else next(
            (values[key] for key in key_names if values.get(key)), "",
        )
        if not api_key or not all(33 <= ord(char) <= 126 for char in api_key):
            raise ProviderError("A valid API key is required.", reason="missing_credentials", retryable=False)
        if name in _PLAN_NAMES:
            flag = _PLAN_NAMES[name]
            # An environment flag can also turn off a provider configured in the file.
            if self._environment.get(flag, values.get(flag, "")).strip().lower() != "true":
                raise ProviderError(
                    "The provider requires a confirmed free-tier account.",
                    reason="free_tier_unconfirmed", retryable=False,
                )
        return api_key

    def public_settings(self, name: str) -> dict:
        key_name = _KEY_NAMES[name]
        plan = _PLAN_NAMES.get(name)
        model = None
        try:
            model = self.model(name)
            self.credentials(name)
            state = "configured"
        except ProviderError as exc:
            state = exc.reason
        return {
            "name": name, "model": model, "enabled": name in self.order, "state": state,
            "credential_configured": bool(self._values.get(key_name)),
            "credential_source": "environment" if key_name in self._environment else "local"
            if self._local.get(key_name) else None,
            "requires_free_tier_confirmation": plan is not None,
            "free_tier_confirmed": self._values.get(plan, "").strip().lower() == "true" if plan else None,
        }


def save_provider_settings(order: list[str] | None, changes: list[dict]) -> None:
    local = _read_local_env()
    if order is not None:
        if len(set(order)) != len(order) or any(name not in _MODEL_NAMES for name in order):
            raise ValueError("Provider order must contain distinct supported providers.")
        local[_ORDER_NAME] = ",".join(order)
    for change in changes:
        name = change["name"]
        if change.get("clear_key"):
            local.pop(_KEY_NAMES[name], None)
        if (key := change.get("key")) is not None:
            if not key or key[0] in "'\"" or not all(33 <= ord(char) <= 126 for char in key):
                raise ValueError("A provider key must use printable characters without spaces.")
            local[_KEY_NAMES[name]] = key
        if name in _PLAN_NAMES and change.get("free_tier_confirmed") is not None:
            local[_PLAN_NAMES[name]] = str(change["free_tier_confirmed"]).lower()
    configuration = ProviderConfiguration(local=local)
    for change in changes:
        if change.get("model") is not None:
            name = change["name"]
            local[_MODEL_NAMES[name]] = configuration.model(name, override=change["model"])
    content = "".join(f"{name}={value}\n" for name, value in sorted(local.items()))
    if len(content) > _MAX_CONFIG_SIZE:
        raise ValueError("The local provider configuration exceeds its size limit.")
    write_private_file(config_directory() / ".env.providers", content)


def provider_redactor(*, extra_secrets: Iterable[str] = ()) -> SecretRedactor:
    try:
        secrets = ProviderConfiguration().secrets
    except ProviderError:
        secrets = ()
    return SecretRedactor(extra_secrets=(*secrets, *extra_secrets))
