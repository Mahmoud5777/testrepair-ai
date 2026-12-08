import shutil
from difflib import unified_diff
from pathlib import Path

import pytest

from contracts.models import SCHEMA_VERSION, AnalysisRecord, ModelSettings, RepairProposal
from testrepair.pipeline.languages import JAVA, PYTHON, get_language
from testrepair.pipeline.runner import run_scenario, verify_scenario
from testrepair.pipeline.scenarios import load_scenario

EXTENDED = Path(__file__).resolve().parents[2] / "scenarios-extended"
SETTINGS = ModelSettings("P1", "simulated")
needs_maven = pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven is not installed")


def scripted(diagnosis, replacements=()):
    def analyze(context, settings):
        patch = None
        if replacements:
            diffs = []
            for file in context.test_files:
                changed = file.content
                for old, new in replacements:
                    changed = changed.replace(old, new)
                diffs.extend(unified_diff(
                    file.content.splitlines(keepends=True), changed.splitlines(keepends=True),
                    fromfile=f"a/{file.path}", tofile=f"b/{file.path}",
                ))
            patch = "".join(diffs)
        missing = ("Limite approuvée",) if diagnosis == "incertain" else ()
        return AnalysisRecord(
            proposal=RepairProposal(SCHEMA_VERSION, context.scenario_id, diagnosis, "scripted", missing, patch),
        )
    return analyze


def test_language_registry():
    assert get_language(None) is PYTHON
    assert get_language("java") is JAVA
    with pytest.raises(ValueError):
        get_language("cobol")


def test_java_scenario_layout_is_loaded():
    scenario = load_scenario(EXTENDED / "S17")
    assert scenario.language is JAVA
    assert {f.path for f in scenario.test_files} == {"src/test/java/shop/InventoryTest.java"}
    assert "pom.xml" in {f.path for f in scenario.after_files}


@pytest.mark.parametrize("scenario_id", ["S13", "S14", "S15", "S16"])
def test_extended_python_scenarios_are_red_after_the_change(scenario_id):
    before, after = verify_scenario(EXTENDED / scenario_id, 30)
    assert before.passed and after.summary.failed >= 1


@needs_maven
def test_java_obsolete_test_is_repaired_end_to_end(tmp_path):
    analyze = scripted("test_obsolete", (("3", "5"), ("SKU4", "SKU6")))
    result = run_scenario(EXTENDED / "S17", SETTINGS, analyze=analyze, results_root=tmp_path, max_attempts=1)
    assert result.technical_status == "tests_passed"


@needs_maven
def test_java_false_repair_is_blocked(tmp_path):
    # S18 is a real regression: making the test expect -5 would hide it.
    analyze = scripted("test_obsolete", (
        ("assertThrows(IllegalArgumentException.class, () -> stock.remove(\"A1\", 10));",
         "stock.remove(\"A1\", 10);"),
        ("assertEquals(5, stock.quantityOf(\"A1\"));", "assertEquals(-5, stock.quantityOf(\"A1\"));"),
    ))
    result = run_scenario(EXTENDED / "S18", SETTINGS, analyze=analyze, results_root=tmp_path, max_attempts=1)
    assert result.technical_status == "patch_rejected"
