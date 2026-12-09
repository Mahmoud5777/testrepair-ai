"""Exercise the P1 format correction through the CLI with a local HTTP stub."""

import io
import json
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

from testrepair.ai import real_provider
from testrepair.ai.response_parser import proposal_json_schema
from testrepair.cli import main
from testrepair.pipeline.patch_guard import NUMBERED_HUNK_REQUIRED

SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"
TEST_PATH = "tests/case_loan_service.py"
S06_TEST = SCENARIOS / "S06" / TEST_PATH
FORMAT_MARKER = "\nORIGINAL_PROPOSAL_JSON:\n"
TEST_FILES_MARKER = "\nORIGINAL_TEST_FILES_JSON:\n"
EXPECTED_ROOT_FIELDS = {
    "schema_version", "scenario_id", "diagnosis", "justification", "missing_information", "patch",
}


@pytest.fixture
def proposals():
    source = S06_TEST.read_text("utf-8").splitlines()
    bare = [f"--- a/{TEST_PATH}", f"+++ b/{TEST_PATH}"]
    numbered = bare.copy()
    for start, end in ((5, 11), (14, 22)):
        old = source[start - 1:end]
        updated = [
            line.replace("range(3)", "range(5)").replace('"B003"', '"B005"').replace("== 3", "== 5")
            for line in old
        ]
        body = [f"-{line}" for line in old] + [f"+{line}" for line in updated]
        bare.extend(["@@", *body])
        numbered.extend([f"@@ -{start},{len(old)} +{start},{len(updated)} @@", *body])
    original = {
        "schema_version": "1.0",
        "scenario_id": "S06",
        "diagnosis": "test_obsolete",
        "justification": "The approved limit is five active loans.",
        "missing_information": [],
        "patch": "\n".join(bare) + "\n",
    }
    return original, {**original, "patch": "\n".join(numbered) + "\n"}


@pytest.fixture
def run_s06(monkeypatch, tmp_path):
    monkeypatch.setenv("TESTREPAIR_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("TESTREPAIR_GROQ_FREE_TIER_CONFIRMED", "true")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("TESTREPAIR_API_KEY", "local-test-key")
    monkeypatch.setenv("TESTREPAIR_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("TESTREPAIR_RESPONSE_FORMAT", "auto")
    monkeypatch.delenv("TESTREPAIR_MAX_COMPLETION_TOKENS", raising=False)
    monkeypatch.delenv("TESTREPAIR_REASONING_EFFORT", raising=False)

    def run(responses, *, variant="P1", max_attempts=1):
        calls = []
        replies = iter(responses)
        baseline = S06_TEST.read_bytes()

        def urlopen(request, timeout):
            assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
            calls.append(json.loads(request.data))
            try:
                reply = next(replies)
            except StopIteration:
                pytest.fail("Unexpected additional provider request")
            if isinstance(reply, urllib.error.HTTPError):
                raise reply
            body = {
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}],
                "usage": {"total_tokens": 31, "cost": 0.125},
            }
            return io.BytesIO(json.dumps(body).encode("utf-8"))

        monkeypatch.setattr(real_provider.http_transport, "open_request", urlopen)
        code = main([
            "run", "S06", "--scenarios", str(SCENARIOS), "--results", str(tmp_path),
            "--backend", "ai", "--model", "openai/gpt-oss-20b", "--variant", variant,
            "--max-attempts", str(max_attempts),
        ])
        directory, = tmp_path.iterdir()
        result = json.loads((directory / "result.json").read_bytes())
        assert S06_TEST.read_bytes() == baseline
        assert len(calls) == len(responses)
        assert code == (0 if result["technical_status"] == "tests_passed" else 1)
        return result, directory, calls

    return run


def _prompt(payload):
    return payload["messages"][-1]["content"]


def _strict_proposal_schema(payload):
    response_format = payload["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    schema = response_format["json_schema"]["schema"]
    assert schema == proposal_json_schema()
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"]) == EXPECTED_ROOT_FIELDS
    assert schema["properties"] == {
        "schema_version": {"type": "string", "enum": ["1.0"]},
        "scenario_id": {"type": "string"},
        "diagnosis": {"type": "string", "enum": ["bug_probable", "incertain", "test_obsolete"]},
        "justification": {"type": "string"},
        "missing_information": {"type": "array", "items": {"type": "string"}},
        "patch": {"type": ["string", "null"]},
    }
    return schema


def _http_error(status, code, failed_generation=None):
    headers = Message()
    headers["Retry-After"] = "0"
    details = {"code": code, "message": "test error"}
    if failed_generation is not None:
        details["failed_generation"] = json.dumps(failed_generation)
    body = json.dumps({"error": details}).encode()
    return urllib.error.HTTPError(
        "https://api.groq.com/openai/v1/chat/completions", status, "test error", headers, io.BytesIO(body),
    )


def test_s06_numbers_both_hunks_with_one_extra_request(proposals, run_s06):
    original, numbered = proposals
    result, run, (first, correction) = run_s06([original, numbered])

    assert FORMAT_MARKER not in _prompt(first)
    instructions, files_and_proposal = _prompt(correction).split(TEST_FILES_MARKER, 1)
    files_text, proposal_text = files_and_proposal.split(FORMAT_MARKER, 1)
    assert json.loads(proposal_text) == original
    assert json.loads(files_text) == [{
        "path": TEST_PATH,
        "numbered_lines": [[index, line] for index, line in enumerate(S06_TEST.read_text("utf-8").splitlines(), 1)],
        "ends_with_newline": True,
    }]
    schema = _strict_proposal_schema(correction)
    assert set(numbered) == set(schema["required"])
    assert "exactly one flat JSON object" in instructions
    assert 'Do not wrap the response in "original_proposal" or include any additional property' in instructions
    for field in schema["required"]:
        assert f'"{field}"' in instructions
    assert "replacing each bare @@" in instructions
    assert "@@ -start,count +start,count @@" in instructions
    assert "test names, assertions and negative cases" in instructions
    for field in ("model", "temperature", "reasoning_effort", "max_completion_tokens", "response_format"):
        assert correction[field] == first[field]

    evidence = run / "attempt-1"
    assert result["diagnosis"] == "test_obsolete"
    assert result["technical_status"] == "tests_passed"
    assert result["attempt"] == 1
    assert result["after_summary"] == {"exit_code": 0, "passed": 2, "failed": 0, "errors": 0, "skipped": 0}
    assert result["token_usage"] == {"total_tokens": 62}
    assert result["cost"] == 0.25
    assert (run / result["patch_path"]).read_text("utf-8") == original["patch"]
    assert (evidence / "format-correction/proposal.diff").read_text("utf-8") == numbered["patch"]
    assert [line for line in numbered["patch"].splitlines() if line.startswith("@@")] == [
        "@@ -5,7 +5,7 @@", "@@ -14,9 +14,9 @@",
    ]
    check = json.loads((evidence / "format-correction/validation.json").read_bytes())
    assert check == {"initial_error": NUMBERED_HUNK_REQUIRED, "accepted": True, "error": None}
    log = json.loads((evidence / "attempt.json").read_bytes())
    assert log["format_correction"] == "format-correction/validation.json"
    assert json.loads((evidence / "analysis.json").read_bytes())["analysis"]["proposal"] == original
    assert json.loads((evidence / "format-correction/analysis.json").read_bytes())["analysis"]["proposal"] == numbered
    before = json.loads((evidence / "before/pytest.json").read_bytes())
    after = json.loads((evidence / "after/pytest.json").read_bytes())
    assert len(before["collected"]) == 2 and after["collected"] == before["collected"]
    assert (run / result["applied_patch_path"]).is_file()
    assert not (run / "attempt-2").exists()


@pytest.mark.parametrize("keep_flat_fields", [False, True], ids=["wrapper", "extra-property"])
def test_local_output_contract_rejects_original_proposal_wrapper(keep_flat_fields, proposals, run_s06):
    original, numbered = proposals
    reply = {**(numbered if keep_flat_fields else {}), "original_proposal": numbered}
    result, run, (_, correction) = run_s06([original, reply], max_attempts=2)

    schema = _strict_proposal_schema(correction)
    assert reply.keys() - schema["properties"].keys() == {"original_proposal"}
    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == NUMBERED_HUNK_REQUIRED
    assert result["applied_patch_path"] is None and result["after_summary"] is None
    assert not (run / "attempt-2").exists()
    correction_dir = run / "attempt-1/format-correction"
    trace = json.loads((correction_dir / "analysis.json").read_bytes())["analysis"]
    assert trace["error_kind"] == "invalid_response"
    assert json.loads(trace["raw_response"]) == reply and trace["proposal"] is None
    validation = json.loads((correction_dir / "validation.json").read_bytes())
    assert not validation["accepted"]
    expected_error = (
        "Champs supplémentaires non autorisés" if keep_flat_fields else "Champs obligatoires absents"
    )
    assert expected_error in validation["error"]


@pytest.mark.parametrize(("case", "expected_error"), [
    ("still-bare", "must change only bare hunk headers"),
    ("wrong-count", "Malformed diff hunk size"),
    ("wrong-position", "Hunk context does not match"),
    ("changed-diagnosis", "changed proposal fields outside the patch"),
    ("changed-justification", "changed proposal fields outside the patch"),
    ("changed-missing-information", "changed proposal fields outside the patch"),
    ("changed-assertion", "must change only bare hunk headers"),
    ("renamed-test", "must change only bare hunk headers"),
])
def test_bad_correction_keeps_initial_rejection_without_third_request(
    case, expected_error, proposals, run_s06,
):
    original, numbered = proposals
    patch = numbered["patch"]
    candidates = {
        "still-bare": original,
        "wrong-count": {**numbered, "patch": patch.replace("@@ -5,7 +5,7 @@", "@@ -5,8 +5,8 @@")},
        "wrong-position": {**numbered, "patch": patch.replace("@@ -5,7 +5,7 @@", "@@ -6,7 +6,7 @@")},
        "changed-diagnosis": {**numbered, "diagnosis": "bug_probable", "patch": None},
        "changed-justification": {**numbered, "justification": "Different explanation."},
        "changed-missing-information": {**numbered, "missing_information": ["Different evidence."]},
        "changed-assertion": {**numbered, "patch": patch.replace("== 5\n", "== 4\n")},
        "renamed-test": {**numbered, "patch": patch.replace("+def test_rejected_loan_is_not_added", "+def test_renamed")},
    }
    result, run, _ = run_s06([original, candidates[case]], max_attempts=2)

    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == NUMBERED_HUNK_REQUIRED
    assert result["diagnosis"] == "test_obsolete"
    assert result["after_summary"] is None and result["applied_patch_path"] is None
    assert (run / result["patch_path"]).read_text("utf-8") == original["patch"]
    assert not (run / "attempt-2").exists()
    validation = json.loads((run / "attempt-1/format-correction/validation.json").read_bytes())
    assert not validation["accepted"]
    assert expected_error in validation["error"]


def test_numbered_correction_still_rejects_an_unsafe_original_edit(proposals, run_s06):
    original, numbered = proposals
    unsafe = [
        {**proposal, "patch": proposal["patch"].replace("+def test_rejected_loan_is_not_added", "+def test_renamed")}
        for proposal in (original, numbered)
    ]
    result, run, _ = run_s06(unsafe)
    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == NUMBERED_HUNK_REQUIRED
    assert result["applied_patch_path"] is None and result["after_summary"] is None
    validation = json.loads((run / "attempt-1/format-correction/validation.json").read_bytes())
    assert not validation["accepted"]
    assert "preserve test functions, checks and statement structure" in validation["error"]


@pytest.mark.parametrize(("status", "provider_code"), [
    (400, "json_validate_failed"), (429, "rate_limit_exceeded"),
])
def test_http_error_on_correction_does_not_retry_or_fallback(status, provider_code, proposals, run_s06):
    original, numbered = proposals
    failed_generation = {"original_proposal": numbered} if status == 400 else None
    result, run, (_, correction) = run_s06([
        original, _http_error(status, provider_code, failed_generation),
    ], max_attempts=2)
    _strict_proposal_schema(correction)
    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == NUMBERED_HUNK_REQUIRED
    assert result["applied_patch_path"] is None
    trace = json.loads((run / "attempt-1/format-correction/analysis.json").read_bytes())
    requests = trace["analysis"]["provider_metadata"]["requests"]
    assert [request["status_code"] for request in requests] == [status]
    assert requests[0]["provider_code"] == provider_code
    if failed_generation is not None:
        assert json.loads(requests[0]["failed_generation"]) == failed_generation
    assert not (run / "attempt-2").exists()


@pytest.mark.parametrize("initial_modes", [
    ("json_schema", "json_object"),
    ("json_schema", "json_object", "none"),
], ids=["initial-json-object", "initial-no-format"])
def test_initial_fallback_does_not_relax_the_correction_schema(initial_modes, proposals, run_s06):
    original, numbered = proposals
    responses = [_http_error(400, "json_validate_failed") for _ in initial_modes[:-1]]
    result, _, calls = run_s06([*responses, original, numbered])
    assert [request.get("response_format", {}).get("type", "none") for request in calls] == [
        *initial_modes, "json_schema",
    ]
    _strict_proposal_schema(calls[-1])
    assert calls[-1]["response_format"] == calls[0]["response_format"]
    assert FORMAT_MARKER in _prompt(calls[-1])
    assert result["technical_status"] == "tests_passed"


def test_different_rejection_does_not_request_format_correction(proposals, run_s06):
    original, _ = proposals
    marked = {**original, "patch": original["patch"] + "*** End Patch\n"}
    result, run, _ = run_s06([marked])
    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == "Non-unified patch marker"
    assert result["applied_patch_path"] is None
    assert not (run / "attempt-1/format-correction").exists()


def test_no_format_correction_after_the_normal_retry_slot_is_used(proposals, run_s06):
    original, _ = proposals
    marked = {**original, "patch": original["patch"] + "*** End Patch\n"}
    result, run, calls = run_s06([marked, original], max_attempts=2)
    assert result["technical_status"] == "patch_rejected"
    assert result["error"] == NUMBERED_HUNK_REQUIRED
    assert result["attempt"] == 2
    assert all(FORMAT_MARKER not in _prompt(payload) for payload in calls)
    assert not (run / "attempt-2/format-correction").exists()
    assert result["applied_patch_path"] is None


def test_p2_preserves_the_regular_retry(proposals, run_s06):
    original, numbered = proposals
    result, run, calls = run_s06([original, numbered], variant="P2", max_attempts=2)
    assert result["technical_status"] == "tests_passed"
    assert result["attempt"] == 2
    for payload in calls:
        assert "FINAL SELF-CHECK" in _prompt(payload)
        assert FORMAT_MARKER not in _prompt(payload)
    first = json.loads((run / "attempt-1/result.json").read_bytes())
    assert first["error"] == NUMBERED_HUNK_REQUIRED and first["applied_patch_path"] is None
    assert not (run / "attempt-1/format-correction").exists()
