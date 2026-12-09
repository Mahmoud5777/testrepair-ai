from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from testrepair.analysis.diagnostic_contract import DiagnosticContractV1, DiagnosticVerification, ExaminedState
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.persistence import AnalysisStore


@pytest.fixture
def recorded_evidence():
    state = ExaminedState(
        analysis_id="recorded-analysis", execution_id=12, phase="head",
        commit="a" * 40, working_tree_status="clean", workspace_mode="copy", test_result_id=45,
    )
    return DiagnosticVerification(state, "failed", frozenset({"e1", "req-confirmed", "cmp-44-45"}))


@pytest.fixture
def payload(recorded_evidence):
    return {
        "contract_version": "1.0",
        "business_category": "uncertain",
        "technical_status": "failed",
        "summary": "The test and checkout were examined.",
        "explanation": "The expectation and observed behavior differ.",
        "evidence_ids": ["e1", "req-confirmed", "cmp-44-45"],
        "hypotheses": [{"id": "expectation", "summary": "The expectation may be outdated.",
                        "confidence": "low", "evidence_ids": ["e1"]}],
        "confidence": "low",
        "missing_information": [],
        "limitations": [],
        "examined_state": recorded_evidence.state.model_dump(),
        "provider": {"provider": "mock-provider", "model": "mock-model"},
        "prompt_version": "root-cause-advisor/2",
        "created_at": datetime(2026, 1, 2, 10, tzinfo=UTC),
    }


@pytest.mark.parametrize("category", ["test_obsolete", "bug_probable", "uncertain"])
def test_valid_business_categories_round_trip(category, payload, recorded_evidence):
    original = DiagnosticContractV1.model_validate(payload | {"business_category": category}, context=recorded_evidence)
    decoded = DiagnosticContractV1.model_validate_json(original.model_dump_json(), context=recorded_evidence)
    assert decoded == original and decoded.business_category == category
    assert decoded.created_at == payload["created_at"]


def test_environment_error_is_a_technical_status(payload, recorded_evidence):
    verified = DiagnosticVerification(recorded_evidence.state, "environment_error", recorded_evidence.evidence_ids)
    payload["technical_status"] = "environment_error"
    payload["business_category"] = None
    result = DiagnosticContractV1.model_validate(payload, context=verified)
    assert result.technical_status == "environment_error" and result.business_category is None
    with pytest.raises(ValidationError):
        DiagnosticContractV1.model_validate(payload | {"business_category": "bug_probable"}, context=verified)


@pytest.mark.parametrize("missing", ["contract_version", "summary", "evidence_ids", "examined_state", "created_at"])
def test_missing_required_fields_are_rejected(missing, payload, recorded_evidence):
    payload.pop(missing)
    with pytest.raises(ValidationError, match=missing):
        DiagnosticContractV1.model_validate(payload, context=recorded_evidence)


@pytest.mark.parametrize("change", [
    {"business_category": "incertain"},
    {"business_category": "environment_error"},
    {"contract_version": "2.0"},
    {"evidence_ids": ["req-invented"]},
    {"requirement_ids": ["req-invented"]},
    {"evidence_ids": ["cmp-11-99"]},
    {"evidence_ids": [{"file": "invented.py", "line": 99}]},
    {"hypotheses": [{"id": "invented", "summary": None, "confidence": "high", "evidence_ids": ["e999"]}]},
])
def test_invalid_categories_versions_and_evidence_are_rejected(change, payload, recorded_evidence):
    with pytest.raises(ValidationError):
        DiagnosticContractV1.model_validate(payload | change, context=recorded_evidence)


@pytest.mark.parametrize("state_change", [
    {"execution_id": 99}, {"test_result_id": 999}, {"commit": "b" * 40}, {"phase": "base"},
    {"file": "invented.py", "line": 12},
])
def test_examined_state_must_match_the_record(state_change, payload, recorded_evidence):
    payload["examined_state"].update(state_change)
    with pytest.raises(ValidationError):
        DiagnosticContractV1.model_validate(payload, context=recorded_evidence)


def test_verification_context_is_required(payload):
    with pytest.raises(ValidationError, match="evidence IDs are required"):
        DiagnosticContractV1.model_validate(payload)


def test_historical_incertain_report_is_read_without_reinterpreting_it(tmp_path):
    storage = tmp_path / "storage"
    with AnalysisStore(storage) as store:
        analysis_id = store.create_analysis(tmp_path, language="python")
        execution_id = store.record_execution(analysis_id, phase="head", framework="pytest", status="failed")
        legacy = {"schema_version": 1, "execution": {"id": execution_id},
                  "diagnostics": [{"diagnosis": "incertain", "root_cause": None}]}
        store.record_failure_report(analysis_id, execution_id, legacy)
    with AnalysisStore(storage) as store:
        assert DiagnosticService(store).report(analysis_id) == legacy
        assert store.get_analysis(analysis_id)["failure_reports"] == [legacy]
