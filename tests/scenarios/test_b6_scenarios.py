import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ("S09", "S10", "S12")


def test_b6_scenario_files_are_complete():
    for scenario_id in SCENARIOS:
        base = ROOT / "scenarios" / scenario_id
        assert (base / "before" / "src").is_dir()
        assert (base / "after" / "src").is_dir()
        assert (base / "tests").is_dir()
        assert (base / "requirements.md").is_file()
        assert (base / "manifest.json").is_file()


def test_b6_manifests_do_not_expose_ground_truth():
    forbidden = {"expected_diagnosis", "expected_verdict", "ground_truth", "label"}
    for scenario_id in SCENARIOS:
        manifest = json.loads(
            (ROOT / "scenarios" / scenario_id / "manifest.json").read_text(encoding="utf-8")
        )
        assert not (forbidden & set(manifest))


def test_b6_ground_truth_is_stored_separately():
    labels_path = ROOT / "evaluation" / "labels_b6.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    assert set(labels) == set(SCENARIOS)
    assert labels["S09"]["expected_diagnosis"] == "bug_probable"
    assert labels["S10"]["expected_diagnosis"] == "bug_probable"
    assert labels["S12"]["expected_diagnosis"] == "incertain"


def test_s09_and_s10_are_bug_regression_scenarios():
    for scenario_id in ("S09", "S10"):
        manifest = json.loads(
            (ROOT / "scenarios" / scenario_id / "manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["category"] == "bug"


def test_s12_documents_missing_contract_information():
    requirements = (ROOT / "scenarios" / "S12" / "requirements.md").read_text(encoding="utf-8")
    assert "compatibilité" in requirements.lower()
    assert "incertain" not in requirements.lower()
    assert "diagnostic approprié" not in requirements.lower()
