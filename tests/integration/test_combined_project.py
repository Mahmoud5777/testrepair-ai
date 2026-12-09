import json
from pathlib import Path

import pytest

from testrepair.evaluation.reporting import build_report, load_labels, load_results
from testrepair.ai import real_provider
from testrepair.cli import main
from testrepair.evaluation.evaluate import evaluate_record

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("header", "context", "expected_status"), [
    ("@@ -1,4 +1,4 @@", " \n \n def test_find_existing_book():\n", "tests_passed"),
    ("@@ -1,2 +1,2 @@", "", "patch_rejected"),
])
def test_pipeline_checks_p2_diff_from_http_provider(header, context, expected_status, monkeypatch, tmp_path):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.setenv("TESTREPAIR_GROQ_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("TESTREPAIR_API_KEY", "mock-api-key")
    monkeypatch.setenv("TESTREPAIR_BASE_URL", "https://api.groq.com/openai/v1")
    calls = []
    proposed_patch = (
        f"--- a/tests/case_library.py\n+++ b/tests/case_library.py\n{header}\n"
        "-from library import Library\n+from catalog.library import Library\n"
        f"{context}"
    )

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
                "patch": proposed_patch,
            }
            return json.dumps({
                "choices": [{"message": {"content": json.dumps(proposal)}}],
                "usage": {"total_tokens": 31},
            }).encode()

    def urlopen(request, timeout):
        payload = json.loads(request.data)
        calls.append((payload, timeout))
        assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
        return Reply()

    monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
    code = main(["run", "S04", "--scenarios", str(ROOT / "scenarios"), "--backend", "ai",
                 "--variant", "P2", "--provider-timeout", "15", "--max-attempts", "1",
                 "--results", str(tmp_path)])
    assert code == (0 if expected_status == "tests_passed" else 1)

    (payload, timeout), = calls
    assert payload["model"] == "qwen/qwen3.8-27b"
    assert timeout == 15
    prompt = payload["messages"][-1]["content"]
    assert "FINAL SELF-CHECK" in prompt
    assert '"scenario_id": "S04"' in prompt
    assert "reference_equivalent" not in prompt

    row, = load_results(tmp_path)
    assert row["technical_status"] == expected_status
    assert row["diagnosis"] == "test_obsolete"
    assert row["model_id"] == "qwen/qwen3.8-27b"
    run = tmp_path / row["run_id"]
    assert row["patch"] == proposed_patch
    assert (run / row["patch_path"]).read_bytes() == proposed_patch.encode("utf-8")
    if expected_status == "patch_rejected":
        assert row["error"] == "Malformed diff hunk size"
        assert row["applied_patch_path"] is None
        assert row["after_summary"] is None
        return

    assert row["after_summary"] == {"exit_code": 0, "passed": 2, "failed": 0, "errors": 0, "skipped": 0}
    assert (run / row["applied_patch_path"]).read_text("utf-8") == (
        "--- a/tests/case_library.py\n+++ b/tests/case_library.py\n@@ -1,4 +1,4 @@\n"
        "-from library import Library\n+from catalog.library import Library\n"
        " \n \n def test_find_existing_book():\n"
    )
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
