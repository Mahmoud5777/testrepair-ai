from hashlib import sha256
from os import link

import pytest

from testrepair.analysis.pytest_evidence import ObservedCall, SourceExcerpt
from testrepair.pipeline.patch_guard import PatchError, canonical_diff, strict_patch_edits
from testrepair.pipeline.workspace import workspace_fingerprint
from testrepair.redaction import SecretRedactor
from testrepair.repair.generator import Abstain, PatchTarget, propose, read_python_file
from testrepair.repair.guardrails import verify_patch


def target_in(tmp_path, kind, before):
    filename = "calculation.py" if kind == "source_patch" else "checks/test_value.py"
    file = tmp_path / filename
    file.parent.mkdir(parents=True, exist_ok=True)
    raw = before.encode("utf-8")
    file.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    call = ObservedCall(
        symbol="calculation.value", args=[], kwargs={}, expected=2, actual=1,
        source=SourceExcerpt(file="calculation.py", role="source", line=1, start_line=1, lines=["def value():"], sha256=digest),
        test=SourceExcerpt(file="checks/test_value.py", role="test", line=2, start_line=2,
                           lines=["    assert value() == 2"], sha256=digest),
    )
    target = PatchTarget(
        analysis_id="analysis", execution_id=1, diagnosis_id="diagnosis", patch_type=kind,
        node_id="checks/test_value.py::test_value", call=call, snapshot_sha256=workspace_fingerprint(tmp_path),
        evidence_ids=["e1"], requirement_ids=["req-1"], expected_behavior="Return the documented value.",
    )
    return target, file


@pytest.mark.parametrize(("kind", "before", "after"), [
    ("source_patch", "def value():\r\n    return 1\r\n", "def value():\r\n    return 2\r\n"),
    ("test_patch", "def test_value():\n    assert value() == 2\n", "def test_value():\n    assert value() == 1\n"),
])
def test_proposal_changes_only_the_supported_literal_and_preserves_line_endings(tmp_path, kind, before, after):
    target, file = target_in(tmp_path, kind, before)
    filename = target.excerpt.file
    raw = file.read_bytes()
    source = read_python_file(tmp_path, filename)
    result = propose(target, source, SecretRedactor())
    assert source.encode(strict_patch_edits(result.diff, {filename: source.text})[filename][1]) == after.encode()
    assert file.read_bytes() == raw
    file.write_bytes(b"# edited" + source.newline.encode("utf-8") + raw)
    with pytest.raises(Abstain, match="diffère") as raised:
        propose(target, read_python_file(tmp_path, filename), SecretRedactor())
    assert raised.value.code == "stale"
    assert workspace_fingerprint(tmp_path) != target.snapshot_sha256


@pytest.mark.parametrize(("kind", "target_path", "updated", "check"), [
    ("source_patch", "calculation.py", "def value():\n    return (\n", "syntax"),
    ("source_patch", "../outside.py", "def value():\n    return 2\n", "paths_and_diff"),
    ("source_patch", "C:/outside.py", "def value():\n    return 2\n", "paths_and_diff"),
    ("source_patch", "conftest.py", "def value():\n    return 2\n", "paths_and_diff"),
    ("source_patch", "calculation.py", "def value():\n    return 2\nother_flag = True\n", "scope"),
    ("source_patch", "calculation.py", "def value(unrelated=0):\n    return 2\n", "scope"),
    ("source_patch", "calculation.py", "def value():\n    password = 'fixture-data'\n    return 2\n", "secrets"),
    ("test_patch", "checks/test_value.py", "def test_value():\n    pass\n", "assertions"),
    ("test_patch", "checks/test_value.py", "def test_value():\n    assert value()\n", "assertions"),
    ("test_patch", "checks/test_value.py", "def test_value():\n    pytest.skip()\n", "test_disabling"),
])
def test_guardrails_refuse_unsafe_candidates_without_writing(tmp_path, kind, target_path, updated, check):
    original = "def value():\n    return 1\n" if kind == "source_patch" else "def test_value():\n    assert value() == 2\n"
    target, file = target_in(tmp_path, kind, original)
    source = read_python_file(tmp_path, target.excerpt.file)
    diff = canonical_diff({target_path: (original, updated)})
    result = verify_patch(target, source, diff, SecretRedactor())
    assert result.diff is None and result.updated is None
    assert len(result.checks) == 7
    assert {item["code"]: item["status"] for item in result.checks}[check] == "rejected"
    assert file.read_bytes().decode() == original


def test_guardrail_refuses_protected_python_even_when_it_exists(tmp_path):
    (tmp_path / "conftest.py").write_text("pass\n")
    with pytest.raises(PatchError, match="Protected"):
        read_python_file(tmp_path, "conftest.py")


def test_a_shared_inode_is_not_an_edit_target(tmp_path):
    file = tmp_path / "module.py"
    file.write_text("pass\n")
    link(file, tmp_path / "other.py")
    with pytest.raises(PatchError, match="unlinked"):
        read_python_file(tmp_path, "module.py")


def test_ambiguous_source_edit_is_marked_for_human_review(tmp_path):
    target, _ = target_in(tmp_path, "source_patch", "def value(name):\n    return 1\n")
    source = read_python_file(tmp_path, target.excerpt.file)
    result = verify_patch(target, source, propose(target, source, SecretRedactor()).diff, SecretRedactor())
    assert result.updated == "def value(name):\n    return 2\n"
    assert any(check["status"] == "manual_review" for check in result.checks)
