"""Expurge les identifiants d'API avant la journalisation et la persistance."""

import os
import re
from collections.abc import Iterable
from html import escape
from json import dumps
from typing import Any

_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_API_KEY = re.compile(r"\b(?:gsk_[A-Za-z0-9_-]{12,}|(?:sk|xai)-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{35})")
_SENSITIVE_FIELDS = ("apikey", "authorization", "accesstoken", "clientsecret")
_QUERY_SECRET = re.compile(r"""(?i)([?&](?:key|api[_-]?key|access[_-]?token)=)[^&\s"'<>]+""")
_ASSIGNMENT = re.compile(
    r'''(?ix)
    (\b(?:[\w-]*api[_-]?key|authorization|access[_-]?token|client[_-]?secret)
    ["']?[ \t]*[:=][ \t]*)
    ("(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|
     (?:bearer[ \t]+)?[^\s,"'<>{}\[\]\\]+)
    '''
)
_MASK = "[REDACTED]"


def redact_secrets(text: str, api_key: str | None = None) -> str:
    text = _BEARER.sub(f"Bearer {_MASK}", text)
    if api_key:
        text = text.replace(api_key, _MASK)
    return _API_KEY.sub(_MASK, text).encode("utf-8", errors="backslashreplace").decode("utf-8")


def _sensitive_field(name: str) -> bool:
    return re.sub(r"[^a-z0-9]", "", name.lower()).endswith(_SENSITIVE_FIELDS)


def _mask_assignment(match: re.Match) -> str:
    value = match[2]
    quote = value[0] if value[0] in ('"', "'") else ""
    return f"{match[1]}{quote}{_MASK}{quote}"


class SecretRedactor:
    def __init__(self, *, extra_secrets: Iterable[str] = ()) -> None:
        known = {value for name, value in os.environ.items() if value and _sensitive_field(name)}
        known.update(value for value in extra_secrets if value)
        variants = known | {escape(value) for value in known} | {dumps(value)[1:-1] for value in known}
        pattern = "|".join(re.escape(value) for value in sorted(variants, key=len, reverse=True))
        self._known = re.compile(pattern) if pattern else None

    def text(self, text: str) -> str:
        if self._known is not None:
            text = self._known.sub(_MASK, text)
        text = _QUERY_SECRET.sub(rf"\g<1>{_MASK}", text)
        return redact_secrets(_ASSIGNMENT.sub(_mask_assignment, text))

    def optional(self, text: str | None) -> str | None:
        return None if text is None else self.text(text)

    def value(self, data: Any) -> Any:
        if isinstance(data, str):
            return self.text(data)
        if isinstance(data, dict):
            return {
                self.text(key): _MASK if _sensitive_field(key) else self.value(value)
                for key, value in data.items()
            }
        if isinstance(data, (list, tuple)):
            result = []
            sensitive_argument = False
            for value in data:
                result.append(_MASK if sensitive_argument else self.value(value))
                sensitive_argument = (
                    isinstance(value, str) and value.startswith("--") and _sensitive_field(value)
                )
            return result
        return data
