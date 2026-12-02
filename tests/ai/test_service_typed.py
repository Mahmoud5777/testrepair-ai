import json
from dataclasses import dataclass

from testrepair.ai.service import AIService
from testrepair.contracts import ContextFile, ModelSettings, RepairContext, RepairProposal


@dataclass
class StubResponse:
    raw_text: str
    model_id: str = "stub-model"
    duration_seconds: float = 0.01
    token_usage: dict | None = None
    cost: float | None = None


class StubProvider:
    model_id = "stub-model"

    def __init__(self, raw_text):
        self.raw_text = raw_text

    def generate(self, prompt, timeout=60):
        assert "S04" in prompt
        return StubResponse(self.raw_text, token_usage={"total_tokens": 12})


def valid_response():
    return json.dumps({
        "schema_version": "1.0",
        "scenario_id": "S04",
        "diagnosis": "test_obsolete",
        "justification": "The class was moved to another module.",
        "missing_information": [],
        "patch": "--- a/tests/test_book.py\n+++ b/tests/test_book.py\n@@ -1 +1 @@\n-old\n+new\n",
    })


def context():
    return RepairContext(
        schema_version="1.0",
        run_id="b2-run-001",
        scenario_id="S04",
        requirements="The Book class has moved.",
        source_files=(ContextFile("src/library/book.py", "class Book: pass"),),
        test_files=(ContextFile("tests/test_book.py", "from old import Book"),),
    )


def test_typed_service_returns_analysis_record_and_logs(tmp_path):
    settings = ModelSettings(prompt_variant="P1", log_dir=str(tmp_path))
    record = AIService(StubProvider(valid_response())).analyze(context(), settings)

    assert record.technical_status == "success"
    assert isinstance(record.proposal, RepairProposal)
    assert record.proposal.diagnosis == "test_obsolete"
    assert record.model_id == "stub-model"
    assert record.token_usage == {"total_tokens": 12}
    log_path = tmp_path / "b2-run-001_P1_attempt1.json"
    assert log_path.exists()
    log = json.loads(log_path.read_text(encoding="utf-8"))
    assert log["scenario_id"] == "S04"
    assert log["parsed_response"]["diagnosis"] == "test_obsolete"


def test_typed_service_records_invalid_response(tmp_path):
    record = AIService(StubProvider("not-json")).analyze(
        context(), ModelSettings(log_dir=str(tmp_path))
    )
    assert record.proposal is None
    assert record.technical_status == "invalid_response"
    assert record.error
    assert list(tmp_path.glob("*.json"))


def test_legacy_dict_api_remains_available(tmp_path):
    ctx = context().to_dict()
    result = AIService(StubProvider(valid_response()), log_dir=tmp_path).analyze(
        ctx, prompt_variant="P1"
    )
    assert isinstance(result, dict)
    assert result["technical_status"] == "success"
    assert result["proposal"]["scenario_id"] == "S04"


def test_bug_diagnosis_returns_typed_proposal_without_patch(tmp_path):
    raw = json.dumps({
        "schema_version": "1.0",
        "scenario_id": "S04",
        "diagnosis": "bug_probable",
        "justification": "The implementation violates the requirement.",
        "missing_information": [],
        "patch": None,
    })
    record = AIService(StubProvider(raw)).analyze(
        context(), ModelSettings(log_dir=str(tmp_path))
    )
    assert record.proposal.diagnosis == "bug_probable"
    assert record.proposal.patch is None
