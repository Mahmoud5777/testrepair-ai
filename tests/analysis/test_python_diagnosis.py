import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from testrepair.analysis.diagnostic_ai import _parse_responses
from testrepair.analysis.diagnostic_inputs import SavedInputs
from testrepair.analysis.failures import Failure
from testrepair.analysis.pytest_evidence import ObservedCall, PytestObservation, SourceExcerpt, read_observations
from testrepair.analysis.python_diagnosis import PythonDiagnosisEngine
from testrepair.pipeline.external_pytest_worker import EvidenceRecorder
from testrepair.redaction import SecretRedactor


@pytest.fixture
def saved_call():
    test = SourceExcerpt(
        file="quality/test_example.py", role="test", line=4, start_line=3,
        lines=["def test_result():", "    assert normalize(-2) == -1"],
    )
    source = SourceExcerpt(
        file="formatting.py", role="source", line=1, start_line=1,
        lines=["def normalize(value):", "    return value + 2"],
    )
    call = ObservedCall(symbol="formatting.normalize", args=[-2], kwargs={}, expected=-1, actual=0,
                        test=test, source=source)
    return PytestObservation(node_id="quality/test_example.py::test_result", name="test_result",
                             classname="quality.test_example", phase="call", excerpts=[test], call=call)


def requirement(id, text):
    return {"id": id, "text": text, "relative_path": "spec.md", "start_line": 4, "end_line": 4}


@pytest.mark.parametrize(("extra", "category"), [
    ([], "bug_probable"),
    ([requirement("req-second", "`formatting.normalize(-2) == 2`")], "uncertain"),
])
def test_matching_signed_literal_arguments_and_conflicting_requirements(saved_call, extra, category):
    primary = requirement("req-first", "`formatting.normalize(-2)` doit renvoyer `-1`.")
    saved = SavedInputs("verified-artifact", SimpleNamespace(pytest_observations=[saved_call], repository_subdirectory="."))
    execution = {"test_cases": [{"id": 12, "name": "test_result", "classname": "quality.test_example", "status": "failed"}]}
    engine = PythonDiagnosisEngine(saved, execution, {"status": "available", "items": [primary, *extra]},
                                   {"status": "unavailable", "reason": "missing_git_history"})
    failure = Failure("test_result", "quality.test_example", None, "AssertionError", None, "test", (), (), (), result_id=12)
    facts = []
    decision = engine.assess(failure, facts)
    assert decision.category == category
    assert set(decision.evidence_ids) <= {fact["id"] for fact in facts}
    assert decision.confidence == "low"
    if extra:
        assert "contradictoires" in decision.reason and decision.missing
    else:
        assert decision.requirement_ids == ("req-first",)


@pytest.mark.parametrize("change", [
    {"file": "../private.py"}, {"file": "C:/private.py"}, {"file": ".venv/private.py"},
    {"line": 400}, {"start_line": 0},
])
def test_excerpt_rejects_unverified_locations(change):
    with pytest.raises(ValidationError):
        SourceExcerpt.model_validate({"file": "module.py", "role": "source", "line": 5,
                                      "start_line": 5, "lines": ["def test(): pass"]} | change)


def test_private_values_are_removed_from_observations_before_persistence(saved_call):
    raw = saved_call.model_dump()
    sensitive = "private-fixture-operand"
    raw["call"]["actual"] = sensitive
    raw["excerpts"][0]["lines"][0] = f"    value = {sensitive!r}"
    safe, = read_observations([raw], SecretRedactor(extra_secrets=(sensitive,)))
    assert safe.call is None
    assert safe.excerpts[0].lines[0] == "[REDACTED]"
    assert sensitive not in safe.model_dump_json()


def test_source_excerpt_uses_python_line_numbers_in_unicode_files(tmp_path):
    file = tmp_path / "module.py"
    file.write_bytes("tag = 'left\u2028right'\r\ndef value():\r\n    return 1\r\n".encode("utf-8"))
    recorder = EvidenceRecorder(tmp_path)
    excerpt = recorder.excerpt(recorder.document(file), 2, "source")
    assert excerpt["lines"][excerpt["line"] - excerpt["start_line"]] == "def value():"


def test_provider_can_only_confirm_the_candidate_with_its_required_evidence():
    case = {
        "case": "d1", "evidence": [{"id": item} for item in ("e1", "e2", "e3")],
        "business_candidate": {"category": "bug_probable", "required_evidence": ["e2", "e3"],
                               "confidence_ceiling": "medium"},
    }
    offered = {"case": "d1", "category": "bug_probable", "evidence": ["e2", "e3"], "confidence": "high"}
    accepted, issue = _parse_responses(json.dumps({"decisions": [offered]}), [case])
    assert issue is None and accepted["d1"]["confidence"] == "medium"
    for change in (
        {"category": "test_obsolete"}, {"evidence": ["e1", "e2"]}, {"evidence": ["e2", "e3", "req-made-up"]},
        {"file": "missing.py", "line": 100}, {"case": "d2"},
    ):
        assert _parse_responses(json.dumps({"decisions": [offered | change]}), [case])[1] == "schema_validation_failed"
