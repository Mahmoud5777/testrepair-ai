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
