import pytest

from testrepair.contracts import (
    AnalysisRecord, ContextFile, FailureInfo, ModelSettings,
    RepairContext, RepairProposal,
)


def test_context_round_trip():
    context = RepairContext(
        schema_version="1.0",
        run_id="run-001",
        scenario_id="S04",
        requirements="The class was moved.",
        source_files=(ContextFile("src/book.py", "class Book: pass"),),
        test_files=(ContextFile("tests/test_book.py", "def test_book(): pass"),),
        failures=(FailureInfo("tests/test_book.py::test_book", "call", "ImportError"),),
        code_diff="diff --git a/src/book.py b/src/book.py",
        attempt=1,
    )
    restored = RepairContext.from_dict(context.to_dict())
    assert restored == context


def test_context_rejects_unknown_fields():
    with pytest.raises(ValueError):
        RepairContext.from_dict({
            "run_id": "r", "scenario_id": "S04", "requirements": "",
            "expected_diagnosis": "test_obsolete",
        })


def test_context_rejects_invalid_attempt():
    with pytest.raises(ValueError):
        RepairContext("1.0", "r", "S04", "", attempt=3)


def test_proposal_requires_patch_for_obsolete_test():
    with pytest.raises(ValueError):
        RepairProposal("1.0", "S04", "test_obsolete", "Old import", patch=None)


def test_proposal_for_bug_must_not_include_patch():
    with pytest.raises(ValueError):
        RepairProposal("1.0", "S09", "bug_probable", "Duplicate IDs accepted", patch="...")


def test_uncertain_proposal_requires_missing_information():
    with pytest.raises(ValueError):
        RepairProposal("1.0", "S12", "incertain", "Not enough context")


def test_settings_validation():
    assert ModelSettings(prompt_variant="P2").prompt_variant == "P2"
    with pytest.raises(ValueError):
        ModelSettings(prompt_variant="P3")


def test_analysis_record_validation():
    with pytest.raises(ValueError):
        AnalysisRecord(None, "error", "", duration_seconds=1)
