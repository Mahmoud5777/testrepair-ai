import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ("S04", "S05", "S06")


def test_b5_scenarios_have_required_structure():
    for scenario_id in SCENARIOS:
        scenario = ROOT / "scenarios" / scenario_id
        assert (scenario / "before").is_dir()
        assert (scenario / "after").is_dir()
        assert (scenario / "tests").is_dir()
        assert (scenario / "requirements.md").is_file()
        assert (scenario / "manifest.json").is_file()


def test_b5_manifests_identify_scenarios_without_ground_truth_labels():
    for scenario_id in SCENARIOS:
        manifest = json.loads(
            (ROOT / "scenarios" / scenario_id / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        assert manifest["scenario_id"] == scenario_id
        forbidden = {"label", "expected_diagnosis", "ground_truth", "verdict"}
        assert forbidden.isdisjoint(manifest)


def test_s04_documents_module_move():
    req = (ROOT / "scenarios/S04/requirements.md").read_text(encoding="utf-8")
    assert "catalog.library" in req
    assert (ROOT / "scenarios/S04/before/library.py").is_file()
    assert (ROOT / "scenarios/S04/after/catalog/library.py").is_file()
    assert (ROOT / "scenarios/S04/tests/case_library.py").is_file()


def test_s05_documents_exception_change():
    req = (ROOT / "scenarios/S05/requirements.md").read_text(encoding="utf-8")
    assert "BookNotFoundError" in req
    assert "UnknownBookError" in req
    assert "pytest.raises" in (ROOT / "scenarios/S05/tests/case_library.py").read_text(
        encoding="utf-8"
    )


def test_s06_preserves_new_boundary_and_negative_case():
    req = (ROOT / "scenarios/S06/requirements.md").read_text(encoding="utf-8")
    before = (ROOT / "scenarios/S06/before/loan_service.py").read_text(encoding="utf-8")
    after = (ROOT / "scenarios/S06/after/loan_service.py").read_text(encoding="utf-8")
    tests = (ROOT / "scenarios/S06/tests/case_loan_service.py").read_text(encoding="utf-8")
    assert "trois" in req and "cinq" in req
    assert "MAX_ACTIVE_LOANS = 3" in before
    assert "MAX_ACTIVE_LOANS = 5" in after
    assert "LoanLimitExceeded" in tests
