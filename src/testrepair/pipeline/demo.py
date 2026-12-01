"""Deterministic responses for the offline CLI demonstration."""

import json
from dataclasses import asdict
from difflib import unified_diff
from time import perf_counter

from contracts.models import (
    SCHEMA_VERSION, AnalysisRecord, ModelSettings, RepairContext, RepairProposal,
)

REPLACEMENTS = {
    "S01": ((".find_book(", ".get_book("),),
    "S02": (("copies=", "quantity="),),
    "S03": (
        (".book_id", '["book_id"]'), (".title", '["title"]'), (".copies", '["copies"]'),
    ),
}


def demo_analyze(context: RepairContext, settings: ModelSettings) -> AnalysisRecord:
    started = perf_counter()
    prompt = json.dumps(asdict(context), ensure_ascii=False)
    scenario = context.scenario_id
    missing = ()
    patch = None
    if scenario in REPLACEMENTS:
        diagnosis = "test_obsolete"
        justification = "Les exigences cibles autorisent l’évolution de l’interface testée."
        diffs = []
        for file in context.test_files:
            changed = file.content
            for old, new in REPLACEMENTS[scenario]:
                changed = changed.replace(old, new)
            diffs.extend(unified_diff(
                file.content.splitlines(keepends=True), changed.splitlines(keepends=True),
                fromfile=f"a/{file.path}", tofile=f"b/{file.path}",
            ))
        patch = "".join(diffs) or None
    elif scenario in {"S07", "S08"}:
        diagnosis = "bug_probable"
        justification = "Le code cible enfreint une règle de disponibilité documentée."
    elif scenario == "S11":
        diagnosis = "incertain"
        justification = "La version cible ne fournit pas la valeur approuvée de la limite."
        missing = ("Limite approuvée d’emprunts actifs dans la version cible.",)
    else:
        return AnalysisRecord(
            error=f"No simulated response for {scenario}", error_kind="provider_error",
            prompt=prompt,
        )
    proposal = RepairProposal(SCHEMA_VERSION, scenario, diagnosis, justification, missing, patch)
    return AnalysisRecord(
        proposal=proposal, prompt=prompt, raw_response=json.dumps(asdict(proposal), ensure_ascii=False),
        duration_seconds=round(perf_counter() - started, 6),
    )
