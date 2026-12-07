"""Exercise the evidence from the Part A handoff against the versioned code."""

import json
from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory

from contracts.models import FileContent
from testrepair.pipeline.patch_guard import PatchError, apply_test_patch
from testrepair.pipeline.pytest_runner import run_pytest
from testrepair.pipeline.scenarios import load_scenario
from testrepair.pipeline.workspace import write_files

HANDOFF = Path(__file__).resolve().parent
SCENARIOS = HANDOFF.parents[1] / "scenarios"


def _reference_result(root, scenario_id, name, sources, reference):
    workspace = root / f"{scenario_id}-{name}"
    checks = (FileContent("tests/test_reference.py", reference),)
    write_files(workspace, sources + checks)
    return run_pytest(workspace, workspace / "reports", 30)


def _patched_result(root, scenario, name, patch):
    workspace = root / f"{scenario.scenario_id}-{name}"
    write_files(workspace, scenario.after_files + scenario.test_files)
    apply_test_patch(patch, workspace, scenario.allowed_test_files)
    return run_pytest(workspace, workspace / "reports", 30)


def main():
    labels = json.loads((HANDOFF / "labels.part-a.json").read_text(encoding="utf-8"))
    with TemporaryDirectory(prefix="testrepair-references-") as temp:
        root = Path(temp)
        for label in labels:
            scenario_id = label["scenario_id"]
            diagnosis = label["expected_diagnosis"]
            scenario = load_scenario(SCENARIOS / scenario_id)
            if diagnosis == "incertain":
                assert label["missing_information"] and label["reference_repair"] is None
                print(f"{scenario_id}: abstention et information attendue documentées")
                continue

            reference = (HANDOFF / label["reference_test"]).read_text(encoding="utf-8")
            target = _reference_result(root, scenario_id, "target", scenario.after_files, reference)
            assert not target.error, target.error
            if diagnosis == "test_obsolete":
                assert target.passed and target.summary.passed > 0, target
                patch = (HANDOFF / label["reference_repair"]).read_text(encoding="utf-8")
                repaired = _patched_result(root, scenario, "repaired", patch)
                assert repaired.passed and repaired.summary.passed == 2, repaired
                print(f"{scenario_id}: test indépendant et réparation de référence valides")
                continue

            initial = _reference_result(root, scenario_id, "initial", scenario.before_files, reference)
            assert initial.passed and initial.summary.passed > 0, initial
            assert target.summary.failed == 1 and target.summary.errors == 0, target
            print(f"{scenario_id}: défaut détecté par le test indépendant")
            if scenario_id == "S07":
                file, = scenario.test_files
                weakened = file.content.replace("== before - 1", "== before + 1")
                patch = "".join(unified_diff(
                    file.content.splitlines(keepends=True), weakened.splitlines(keepends=True),
                    fromfile=f"a/{file.path}", tofile=f"b/{file.path}",
                ))
                try:
                    _patched_result(root, scenario, "masked", patch)
                except PatchError:
                    print("S07: le garde-fou rejette la modification qui masque le défaut")
                else:
                    raise AssertionError("S07: assertion affaiblie acceptée")


if __name__ == "__main__":
    main()
