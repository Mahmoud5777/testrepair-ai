from pathlib import Path

from testrepair.ai.prompt_builder import build_prompt


def sample_context():
    return {
        "schema_version": "1.0",
        "run_id": "prompt-test",
        "scenario_id": "S04",
        "requirements": "The public API moved to a new module.",
        "source_files": [{"path": "src/library.py", "content": "class Library: pass"}],
        "test_files": [{"path": "tests/test_library.py", "content": "from library import Library"}],
        "failures": [{"nodeid": "tests/test_library.py::test_import", "phase": "call",
                      "message": "ImportError", "traceback": "ImportError"}],
        "code_diff": "",
        "attempt": 1,
    }


def test_p1_and_p2_are_available_and_distinct():
    p1 = build_prompt(sample_context(), variant="P1")
    p2 = build_prompt(sample_context(), variant="P2")

    assert isinstance(p1, str) and p1.strip()
    assert isinstance(p2, str) and p2.strip()
    assert p1 != p2
    assert "test_obsolete" in p1 and "bug_probable" in p1 and "incertain" in p1
    assert "test_obsolete" in p2 and "bug_probable" in p2 and "incertain" in p2


def test_both_prompts_include_context_and_json_contract():
    for variant in ("P1", "P2"):
        prompt = build_prompt(sample_context(), variant=variant)
        assert "S04" in prompt
        assert "The public API moved to a new module." in prompt
        assert "missing_information" in prompt
        assert '"patch"' in prompt


def test_prompts_forbid_business_code_changes_and_reference_leakage():
    p1 = build_prompt(sample_context(), variant="P1").lower()
    p2 = build_prompt(sample_context(), variant="P2").lower()

    assert "business source code" in p1 or "business source" in p1
    assert "business source code" in p2
    assert "reference tests" in p2
    assert "ground truth" not in p2



def test_patch_examples_do_not_bias_real_scenario_api_names():
    for variant in ("P1", "P2"):
        prompt = build_prompt(sample_context(), variant=variant)
        assert 'result = library.find_book("B7")' not in prompt
        assert "tests/test_example.py" in prompt
        assert "never copy its path" in prompt.lower()
