import json
from testrepair.ai.fake_provider import FakeProvider
from testrepair.ai.service import AIService

def test_service_returns_valid_proposal_and_logs(tmp_path):
    response = {"schema_version":"1.0","scenario_id":"S04","diagnosis":"incertain",
                "justification":"Le fournisseur simulé reste prudent.",
                "missing_information":["Préciser l'API cible."],"patch":None}
    service = AIService(FakeProvider([response]), log_dir=tmp_path)
    context = {"schema_version":"1.0","run_id":"r1","scenario_id":"S04","requirements":"API change",
               "source_files":[],"test_files":[],"failures":[],"code_diff":"","attempt":1}
    result = service.analyze(context, "P1")
    assert result["technical_status"] == "analyzed"
    assert result["proposal"]["diagnosis"] == "incertain"
    assert list(tmp_path.glob("*.json"))
    saved = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert saved["scenario_id"] == "S04"

def test_invalid_provider_output_is_explicit(tmp_path):
    service = AIService(FakeProvider(["{bad json"]), log_dir=tmp_path)
    context = {"schema_version":"1.0","run_id":"r2","scenario_id":"S04","requirements":"x",
               "source_files":[],"test_files":[],"failures":[],"code_diff":"","attempt":1}
    assert service.analyze(context)["technical_status"] == "invalid_response"
