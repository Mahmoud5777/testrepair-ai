import json
import pytest
from testrepair.ai.response_parser import parse_proposal, InvalidResponse

def valid(**updates):
    data = {"schema_version":"1.0","scenario_id":"S04","diagnosis":"test_obsolete",
            "justification":"Le changement est explicitement autorisé.",
            "missing_information":[],"patch":"--- a/tests/test_x.py\n+++ b/tests/test_x.py"}
    data.update(updates)
    return json.dumps(data)

def test_valid_proposal():
    assert parse_proposal(valid(), "S04")["diagnosis"] == "test_obsolete"

def test_wrong_scenario_rejected():
    with pytest.raises(InvalidResponse):
        parse_proposal(valid(), "S05")

def test_bug_cannot_have_patch():
    with pytest.raises(InvalidResponse):
        parse_proposal(valid(diagnosis="bug_probable"), "S04")

def test_uncertain_requires_missing_information():
    with pytest.raises(InvalidResponse):
        parse_proposal(valid(diagnosis="incertain", patch=None), "S04")

def test_invalid_json_rejected():
    with pytest.raises(InvalidResponse):
        parse_proposal("not-json", "S04")


def test_complete_fenced_json_with_reasoning_prefix():
    raw = "<think>Analysis containing { and }</think>\n" + chr(96) * 3 + "json\n"
    raw += valid(justification='Use {name} and "quoted" text') + "\n" + chr(96) * 3
    assert parse_proposal(raw, "S04")["diagnosis"] == "test_obsolete"


@pytest.mark.parametrize("raw", [
    valid() + valid(), valid()[:-1], "[" + valid() + "]",
    valid().replace('"schema_version":', '"schema_version":"1.0","schema_version":'),
    valid(diagnosis=[]), valid(patch="  "),
    valid(diagnosis="bug_probable", patch=""), valid(missing_information=[" "]),
])
def test_ambiguous_or_nonconforming_response_is_rejected(raw):
    with pytest.raises(InvalidResponse):
        parse_proposal(raw, "S04")
