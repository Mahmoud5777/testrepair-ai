import json
import sys
from pathlib import Path
from types import ModuleType

from contracts.models import AnalysisRecord, RepairProposal
from testrepair.cli import main
from testrepair.pipeline.demo import demo_analyze

SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"


def test_cli_loads_partner_api_and_writes_its_trace(monkeypatch, tmp_path):
    prompts = []

    def analyze(context, settings):
        assert settings.prompt_variant == "P2"
        assert settings.model_id == "integration-test"
        assert settings.timeout_seconds == 12
        prompts.append(context)
        response = demo_analyze(context, settings)
        assert isinstance(response.proposal, RepairProposal)
        return AnalysisRecord(
            proposal=response.proposal, prompt="Integration test P2",
            raw_response=response.raw_response, token_usage={"input": 42},
        )

    service = ModuleType("testrepair.ai.service")
    service.analyze = analyze
    monkeypatch.setitem(sys.modules, service.__name__, service)

    exit_code = main([
        "run", "S01", "--scenarios", str(SCENARIOS), "--results", str(tmp_path),
        "--backend", "ai", "--variant", "P2", "--model", "integration-test",
        "--provider-timeout", "12",
    ])

    assert exit_code == 0
    assert len(prompts) == 1
    run, = tmp_path.iterdir()
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    assert result["technical_status"] == "tests_passed"
    assert result["token_usage"] == {"input": 42}
    analysis = json.loads((run / "attempt-1" / "analysis.json").read_text(encoding="utf-8"))
    assert analysis["analysis"]["prompt"] == "Integration test P2"
    assert analysis["analysis"]["raw_response"]


def test_cli_reports_missing_partner_backend(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "testrepair.ai.service", None)

    exit_code = main([
        "run", "S01", "--scenarios", str(SCENARIOS), "--results", str(tmp_path),
        "--backend", "ai", "--max-attempts", "1",
    ])

    assert exit_code == 1
    run, = tmp_path.iterdir()
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    assert result["technical_status"] == "provider_error"
    assert result["attempt"] == 1
    assert result["stage"] == "analysis"
    assert result["after_summary"] is None
