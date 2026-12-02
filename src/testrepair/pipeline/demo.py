"""Scripted replies for exercising the integrated pipeline offline."""

from dataclasses import asdict
from difflib import unified_diff

from contracts.models import (
    SCHEMA_VERSION, AnalysisRecord, ModelSettings, RepairContext, RepairProposal,
)
from testrepair.ai.fake_provider import FakeProvider
from testrepair.ai.service import analyze_with_provider

REPLACEMENTS = {
    "S01": ((".find_book(", ".get_book("),),
    "S02": (("copies=", "quantity="),),
    "S03": (
        (".book_id", '["book_id"]'), (".title", '["title"]'), (".copies", '["copies"]'),
    ),
    "S04": (("from library import Library", "from catalog.library import Library"),),
    "S05": (("BookNotFoundError", "UnknownBookError"),),
    "S06": (("range(3)", "range(5)"), ('"B003"', '"B005"'), ("== 3", "== 5")),
}
MISSING = {
    "S11": "Limite approuvée d’emprunts actifs dans la version cible.",
    "S12": "Contrat public cible et politique de compatibilité des anciens champs.",
}


def demo_analyze(context: RepairContext, settings: ModelSettings) -> AnalysisRecord:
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
    elif scenario in {"S07", "S08", "S09", "S10"}:
        diagnosis = "bug_probable"
        justification = "Le comportement observé contredit une règle métier documentée."
    elif scenario in MISSING:
        diagnosis = "incertain"
        justification = "La documentation cible ne permet pas de trancher le changement."
        missing = (MISSING[scenario],)
    else:
        return AnalysisRecord(
            error=f"No simulated response for {scenario}", error_kind="provider_error",
        )
    proposal = RepairProposal(SCHEMA_VERSION, scenario, diagnosis, justification, missing, patch)
    provider = FakeProvider([asdict(proposal)], model_id=settings.model_id)
    return analyze_with_provider(context, settings, provider)
