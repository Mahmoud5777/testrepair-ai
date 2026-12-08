
"""Build P1/P2 prompts from public RepairContext only."""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

from contracts.models import FileContent, RepairProposal

from .response_parser import PROPOSAL_FIELDS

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

    # Java scenarios: test files live under src/test/java/ and run with JUnit.
    if any(
        isinstance(file, dict) and str(file.get("path", "")).startswith("src/test/java/")
        for file in public_context.get("test_files", ())
    ):
        template = template.replace("tests/test_example.py", "src/test/java/pkg/ExampleTest.java")
        template = template.replace("the scenario's tests/ directory", "the scenario's src/test/java/ directory")
        template = template.replace("under tests/", "under src/test/java/")
        template = template.replace("inside the scenario's tests/", "inside the scenario's src/test/java/")
        template = template.rstrip() + (
            "\n\nLANGUAGE NOTE: this scenario is a Java/JUnit 5 project. Test files are under "
            "src/test/java/. Preserve every assert*/assertThrows call; never add @Disabled, "
            "Assumptions or an empty catch block.\n"
        )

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


def build_format_correction_prompt(
    proposal: RepairProposal, test_files: tuple[FileContent, ...],
) -> str:
    numbered_files = [
        {
            "path": file.path,
            "numbered_lines": list(enumerate(file.content.removesuffix("\n").split("\n"), start=1)),
            "ends_with_newline": file.content.endswith("\n"),
        }
        for file in test_files
    ]
    fields = ", ".join(f'"{field}"' for field in PROPOSAL_FIELDS)
    return (
        "Correct only the unnumbered unified diff hunk headers in the original proposal.\n"
        f"Return exactly one flat JSON object. Its six root properties must be {fields}.\n"
        'Do not wrap the response in "original_proposal" or include any additional property, '
        "Markdown or prose. The object in ORIGINAL_PROPOSAL_JSON is the response template.\n"
        "Copy the values of schema_version, scenario_id, diagnosis, justification and "
        "missing_information exactly from that object, including the order of array items. "
        "Change only patch by replacing each bare @@ "
        "line with @@ -start,count +start,count @@, including both counts even for a single line.\n"
        "Use the original numbered test lines to locate the old side, counting blank lines. "
        "The new start must account for line-count changes in preceding hunks in the same file. "
        "The old count is context plus removed lines. The new count is context plus added lines.\n"
        "Preserve file headers, existing numbered hunks and every patch body line verbatim. "
        "Keep behavior, test names, assertions and negative cases exactly as in the proposal. "
        "Use standard unified diff prefixes and keep whitespace. Do not add Markdown or other markers.\n"
        "If exact numbering is not possible, return the flat original proposal unchanged.\n\n"
        "ORIGINAL_TEST_FILES_JSON:\n"
        + json.dumps(numbered_files, ensure_ascii=False, indent=2)
        + "\n\nORIGINAL_PROPOSAL_JSON:\n"
        + json.dumps(asdict(proposal), ensure_ascii=False, indent=2)
        + "\n"
    )
