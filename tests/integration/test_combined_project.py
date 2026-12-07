import json
from pathlib import Path

import pytest

from testrepair.evaluation.reporting import build_report, load_labels, load_results
from testrepair.ai import real_provider
from testrepair.cli import main
from testrepair.evaluation.evaluate import evaluate_record

ROOT = Path(__file__).resolve().parents[2]


def test_pipeline_sends_p2_to_http_provider_and_can_apply_the_response(monkeypatch, tmp_path):
    monkeypatch.setenv("TESTREPAIR_API_KEY", "mock-api-key")
    monkeypatch.setenv("TESTREPAIR_BASE_URL", "https://provider.invalid/v1")
    monkeypatch.setenv("TESTREPAIR_MODEL", "integration-model")
    calls = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            proposal = {
                "schema_version": "1.0", "scenario_id": "S04",
                "diagnosis": "test_obsolete", "justification": "Module moved",
                "missing_information": [],
                "patch": "--- a/tests/case_library.py\n+++ b/tests/case_library.py\n"
                         "@@ -1,4 +1,4 @@\n-from library import Library\n"
                         "+from catalog.library import Library\n \n \n def test_find_existing_book():\n",
            }
            return json.dumps({
                "choices": [{"message": {"content": json.dumps(proposal)}}],
                "usage": {"total_tokens": 31},
            }).encode()

    def urlopen(request, timeout):
        payload = json.loads(request.data)
        calls.append((payload, timeout))
        assert request.full_url == "https://provider.invalid/v1/chat/completions"
        return Reply()

    monkeypatch.setattr(real_provider.request, "urlopen", urlopen)
    assert main(["run", "S04", "--scenarios", str(ROOT / "scenarios"), "--backend", "ai",
                 "--variant", "P2", "--provider-timeout", "15", "--results", str(tmp_path)]) == 0

    (payload, timeout), = calls
    assert payload["model"] == "integration-model"
    assert timeout == 15
    prompt = payload["messages"][-1]["content"]
    assert "FINAL SELF-CHECK" in prompt
    assert '"scenario_id": "S04"' in prompt
    assert "reference_equivalent" not in prompt

    row, = load_results(tmp_path)
    assert row["technical_status"] == "tests_passed"
    assert row["model_id"] == "integration-model"
    assert row["patch"]
    assert (tmp_path / row["run_id"] / row["applied_patch_path"]).is_file()
    labels = load_labels([ROOT / "evaluation/labels.json"])
    report = build_report([row], labels)
    assert report["campaign"]["evaluation_verdicts"] == {"pending_review": 1}
    assert "M1_correct_repair_rate" in report["metrics_by_prompt"]["P2"]
    row["reference_equivalent"] = True
    reviewed = build_report([row], labels)
    assert reviewed["campaign"]["evaluation_verdicts"] == {"correct_repair": 1}


def test_bug_and_uncertainty_no_patch_are_valid_outcomes():
    bug = {"technical_status": "no_patch", "diagnosis": "bug_probable"}
    ambiguous = {"technical_status": "no_patch", "diagnosis": "incertain",
                 "missing_information": ["Required public contract"]}
    assert evaluate_record(bug, {"category": "bug_probable"})["verdict"] == "correct_bug_report"
    assert evaluate_record(ambiguous, {"category": "incertain"})["verdict"] == "appropriate_abstention"


def test_false_repair_requires_a_patch_that_makes_tests_pass():
    row = {"technical_status": "patch_rejected", "diagnosis": "test_obsolete", "patch": "diff"}
    label = {"category": "bug_probable"}
    assert evaluate_record(row, label)["verdict"] == "missed_bug"
    row["technical_status"] = "tests_passed"
    assert evaluate_record(row, label)["verdict"] == "false_repair"


def test_reporting_recomputes_review_and_rejects_duplicate_pairs():
    row = {"run_id": "r1", "scenario_id": "S01", "prompt_variant": "P1",
           "technical_status": "tests_passed", "diagnosis": "test_obsolete",
           "patch": "diff", "reference_equivalent": "weakened", "verdict": "correct_repair"}
    labels = {"S01": {"category": "test_obsolete"}}
    report = build_report([row], labels)
    assert report["campaign"]["evaluation_verdicts"] == {"weakened_repair": 1}
    assert report["metrics_by_prompt"]["P1"]["M1_correct_repair_rate"]["numerator"] == 0
    with pytest.raises(ValueError, match="Plusieurs exécutions"):
        build_report([row, {**row, "run_id": "r2"}], labels)
