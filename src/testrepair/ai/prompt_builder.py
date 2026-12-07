
"""Build P1/P2 prompts from public RepairContext only."""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

ALLOWED_FIELDS = (
    "schema_version",
    "run_id",
    "scenario_id",
    "requirements",
    "source_files",
    "test_files",
    "failures",
    "code_diff",
    "attempt",
)

FORBIDDEN_FIELDS = {
    "label",
    "expected_diagnosis",
    "reference_repair",
    "ground_truth",
    "verdict",
    "reference_equivalent",
    "expected_verdict",
}


def _to_json_safe(value: Any) -> Any:
    """Convert dataclasses and nested collections to JSON-compatible values."""
    if is_dataclass(value) and not isinstance(value, type):
        return _to_json_safe(asdict(value))

    if isinstance(value, dict):
        if FORBIDDEN_FIELDS.intersection(value):
            raise ValueError("Le contexte contient des champs réservés à l'évaluation.")
        return {
            str(key): _to_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_to_json_safe(item) for item in value]

    if isinstance(value, Path):
        return str(value)

    return value


def build_prompt(context: dict, variant: str = "P1") -> str:
    if variant not in {"P1", "P2"}:
        raise ValueError("La variante doit être P1 ou P2.")

    if hasattr(context, "to_dict"):
        context = context.to_dict()

    if not isinstance(context, dict):
        raise TypeError("Le contexte doit être un dictionnaire ou RepairContext.")

    if FORBIDDEN_FIELDS.intersection(context):
        raise ValueError(
            "Le contexte contient des champs réservés à l'évaluation."
        )

    public_context = {
        key: _to_json_safe(context[key])
        for key in ALLOWED_FIELDS
        if key in context
    }

    context_json = json.dumps(
        public_context,
        ensure_ascii=False,
        indent=2,
    )

    template_name = "p1.txt" if variant == "P1" else "p2.txt"
    template = files("testrepair.ai").joinpath("prompts", template_name).read_text(encoding="utf-8")

    # Inject the public context. If the template has no placeholder,
    # append the context explicitly.
    if "{{CONTEXT_JSON}}" in template:
        return template.replace("{{CONTEXT_JSON}}", context_json)

    return (
        template.rstrip()
        + "\n\nCONTEXT_JSON:\n"
        + context_json
        + "\n"
    )
