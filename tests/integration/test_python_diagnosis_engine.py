"""Exercise diagnosis using temporary Python projects and real pytest evidence."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from testrepair.ai.fake_provider import FakeProvider
from testrepair.ai.provider import AIProvider, ProviderResponse
from testrepair.analysis import diagnostic_ai
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.cli import main
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.external_runner import ExternalTestRunner
from testrepair.pipeline.git_diff import git_environment


def write(root, relative, body):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8", newline="\n")


@pytest.fixture
def external_project(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    project = tmp_path / "Catalogue privé Café"
    write(project, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["checks here"]\npythonpath = ["app"]\n')
    write(project, "app/catalog.py", "def label(name):\n    return name.capitalize()\n")
    write(project, "checks here/test_labels.py", "from catalog import label\n\ndef test_label():\n    assert label('ada') == 'ADA'\n")
    write(project, "README.md", "# Requirements\n\n- `catalog.label('ada')` must return `'ADA'`.\n")
    return project, tmp_path / "history"


def run(project, storage):
    return ExternalTestRunner().run(project, python=Path(sys.executable), workspace_mode="copy", persist=True,
                                    storage_dir=storage, timeout=25)


def test_bug_probable_reuses_evidence_and_can_be_reread_in_another_process(external_project, tmp_path, capsys):
    project, storage = external_project
    result = run(project, storage)
    assert result["technical_status"] == "tests_failed"
    assert result["workspace"]["cleanup_status"] == "removed"
    # Editing the original after execution cannot change the saved snippets, line spans, or expected behavior.
    write(project, "app/catalog.py", "def label(name):\n    return name.upper()\n")
    write(project, "README.md", "# Requirements\n\n- `catalog.label('ada')` must return `'Ada'`.\n")
    analysis_id = result["analysis_id"]
    assert main(["diagnose", analysis_id, "--summary", "--storage-dir", str(storage)]) == 0
    assert "bug_probable" in capsys.readouterr().out
    child = subprocess.run(
        [sys.executable, "-B", "-m", "testrepair.cli", "report", "--analysis-id", analysis_id, "--storage-dir", str(storage)],
        cwd=tmp_path, capture_output=True, text=True, timeout=20, check=True,
    )
    report = json.loads(child.stdout)
    assert report["business_categories"] == {"bug_probable": 1}
    assert report["comparison"]["reason"] == "missing_git_history"
    diagnosis, = report["diagnostics"]
    contract = diagnosis["contract"]
    assert contract["business_category"] == "bug_probable" and contract["confidence"] == "low"
    assert "'ADA'" in contract["expected_behavior"] and "'Ada'" in contract["observed_behavior"]
    requirement, = report["requirements"]["items"]
    assert contract["requirement_ids"] == [requirement["id"]]
    facts = {fact["id"]: fact for fact in diagnosis["evidence"]}
    used = [facts[key] for key in contract["evidence_ids"]]
    call = next(fact for fact in used if fact["kind"] == "assertion_observation")
    assert (call["file"], call["line"], call["actual"], call["expected_by_test"]) == (
        "checks here/test_labels.py", 4, "Ada", "ADA",
    )
    source = next(fact for fact in used if fact["kind"] == "code_excerpt" and fact["role"] == "source")
    assert source["file"] == "app/catalog.py" and "    return name.capitalize()" in source["lines"]
    assert not any("return name.upper()" in line for line in source["lines"])
    assert contract["examined_state"]["test_result_id"] == call["test_result_id"]
    assert any(fact["kind"] == "recorded_traceback" for fact in facts.values())
    with AnalysisStore(storage) as store:
        assert DiagnosticService(store).report(analysis_id) == report


def test_no_failures_and_no_llm_attempt(external_project):
    project, storage = external_project
    write(project, "app/catalog.py", "def label(name):\n    return name.upper()\n")
    execution = run(project, storage)
    provider = FakeProvider()
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store, provider=provider).diagnose(execution["analysis_id"], backend="ai")
    assert report["diagnostic_status"] == "no_failures" and report["test_totals"] == {"passed": 1}
    assert report["diagnostics"] == []
    assert "Aucun échec" in report["summary"]
    assert provider.calls == []


def test_missing_requirement_leaves_explicit_uncertainty(external_project):
    project, storage = external_project
    (project / "README.md").unlink()
    execution = run(project, storage)
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store).diagnose(execution["analysis_id"])
    contract, = [item["contract"] for item in report["diagnostics"]]
    assert contract["business_category"] == "uncertain"
    assert contract["hypotheses"] and contract["evidence_ids"] and contract["missing_information"]
    assert any("Aucune exigence métier" in item for item in contract["limitations"])
    assert "'Ada'" in contract["observed_behavior"]
    assert report["comparison"]["reason"] == "missing_git_history"


@pytest.mark.parametrize("when", ["collection", "fixture"])
def test_missing_dependency_in_collection_or_setup_is_technical(external_project, when):
    project, storage = external_project
    write(project, "requirements.txt", "dependency-unavailable-in-testrepair-fixture\n")
    dependency = "import dependency_unavailable_in_testrepair_fixture\n"
    tests = ("import pytest\n\n@pytest.fixture\ndef prerequisite():\n    " + dependency
             + "\ndef test_label(prerequisite): pass\n") if when == "fixture" else dependency
    write(project, "checks here/test_labels.py", tests)
    execution = run(project, storage)
    provider = FakeProvider()
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store, provider=provider).diagnose(execution["analysis_id"], backend="ai")
        history = store.get_analysis(execution["analysis_id"])["llm_calls"]
    assert report["diagnostic_status"] == "environment_error"
    assert all(item["contract"]["technical_status"] == "environment_error" for item in report["diagnostics"])
    assert all(item["contract"]["business_category"] is None for item in report["diagnostics"])
    assert report["environment"]["dependency_manager"] == "pip"
    assert history == provider.calls == []


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), "-c", "user.name=TestRepair Fixture", "-c", "user.email=test@example.invalid",
         "-c", "core.autocrlf=false", *args], env=git_environment(repo), encoding="utf-8", timeout=15,
    ).strip()


def commit(repo, text):
    git(repo, "add", "--all")
    git(repo, "commit", "-qm", text)
    return git(repo, "rev-parse", "HEAD")


def test_git_compares_all_transitions_and_distinguishes_a_regression_from_a_documented_change(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    repo = tmp_path / "independent repository"
    project = repo / "packages" / "billing service"
    storage = tmp_path / "storage"
    cases = ("changed", "obsolete", "fixed", "persistent", "stable")
    write(project, "pytest.ini", "[pytest]\npythonpath = src\ntestpaths = checks\n")
    write(project, "checks/test_behavior.py", "from billing import fee\n\n" + "\n".join(
        f"def test_{name}():\n    assert fee(plan={name!r}) == 1\n" for name in cases
    ))

    def state(values, updated=False):
        write(project, "src/billing.py", "def fee(*, plan):\n    return " + repr(dict(zip(cases, values))) + "[plan]\n")
        write(project, "docs/fees.md", "# Acceptance criteria\n\n" + "\n".join(
            f"- `billing.fee(plan={name!r})` must return `{2 if name == 'obsolete' and updated else 1}`."
            for name in cases
        ))

    git(repo, "init", "-q", "-b", "main", "--template=")
    state([1, 1, 9, 9, 1])
    base_ref = commit(repo, "Base behavior")
    base = run(project, storage)
    state([2, 2, 1, 9, 1], updated=True)
    head_ref = commit(repo, "New billing behavior")
    head = run(project, storage)
    with AnalysisStore(storage) as store:
        report = DiagnosticService(store).diagnose(head["analysis_id"], base_analysis_id=base["analysis_id"])
    assert git(repo, "status", "--porcelain") == ""
    comparison = report["comparison"]
    assert comparison["status"] == "available"
    assert (comparison["base"]["commit"], comparison["head"]["commit"]) == (base_ref, head_ref)
    assert comparison["transitions"] == {
        "passed_to_failed": 2, "failed_to_passed": 1, "failed_to_failed": 1, "passed_to_passed": 1,
    }
    assert report["business_categories"] == {"bug_probable": 2, "test_obsolete": 1}
    diagnoses = {item["test_name"]: item for item in report["diagnostics"]}
    obsolete = diagnoses["test_obsolete"]
    assert obsolete["contract"]["business_category"] == "test_obsolete"
    assert "2" in obsolete["contract"]["expected_behavior"] and "1" in obsolete["contract"]["observed_behavior"]
    requirements = [fact for fact in obsolete["evidence"] if fact["kind"] == "requirement"]
    assert {fact["state"] for fact in requirements} == {"base", "head"}
    assert set(obsolete["contract"]["requirement_ids"]) == {fact["requirement_id"] for fact in requirements}
    git_evidence = next(fact for fact in obsolete["evidence"] if fact["kind"] == "commit_diff")
    assert any(change["path"].endswith("/docs/fees.md") and change["hunks"] for change in git_evidence["changes"])
    for name, outcomes in {"test_changed": ("passed", "failed"), "test_persistent": ("failed", "failed")}.items():
        diagnosis = diagnoses[name]
        assert diagnosis["contract"]["business_category"] == "bug_probable"
        proof = next(fact for fact in diagnosis["evidence"] if fact["kind"] == "base_head_test_results")
        assert (proof["base"]["status"], proof["head"]["status"]) == outcomes
        assert proof["id"] in diagnosis["contract"]["evidence_ids"]


class SimulatedAdvisor(AIProvider):
    def __init__(self, name, answer):
        self.provider_name = name
        self.answer = answer
        self.calls = []

    @property
    def model_id(self):
        return "fixture-requested"

    def generate(self, prompt, *, timeout):
        self.calls.append(prompt)
        case, = json.loads(prompt.rsplit("\n", 1)[1])["cases"]
        return ProviderResponse(json.dumps({"decisions": [self.answer(case)]}), self.model_id, 0.0)


def test_ai_confirms_or_abstains_without_leaking_context_and_rejects_forged_evidence(external_project, monkeypatch):
    project, storage = external_project
    analysis_id = run(project, storage)["analysis_id"]
    abstain = SimulatedAdvisor("mock-groq", lambda case: {"case": case["case"], "category": "uncertain", "evidence": []})

    def confirm(case):
        return {"case": case["case"], "category": "bug_probable", "confidence": "high",
                "evidence": case["business_candidate"]["required_evidence"]}

    forged = SimulatedAdvisor("mock-groq", lambda case: confirm(case) | {"evidence": ["unrecorded-requirement"]})
    valid = SimulatedAdvisor("mock-gemini", confirm)
    configurations = SimpleNamespace(order=("groq", "gemini"), secrets=())
    monkeypatch.setattr(diagnostic_ai, "ProviderConfiguration", lambda: configurations)
    providers = {"groq": abstain, "gemini": valid}
    monkeypatch.setattr(diagnostic_ai, "PROVIDERS", {
        "groq": lambda *args, **kwargs: providers["groq"], "gemini": lambda *args, **kwargs: providers["gemini"],
    })
    with AnalysisStore(storage) as store:
        service = DiagnosticService(store)
        abstained = service.diagnose(analysis_id, backend="ai")
        assert abstained["business_categories"] == {"uncertain": 1}
        assert len(abstain.calls) == abstained["advisor"]["attempt_count"] == 1
        assert valid.calls == []
        providers["groq"] = forged
        confirmed = service.diagnose(analysis_id, backend="ai")
        assert confirmed["business_categories"] == {"bug_probable": 1}
        assert [call["status"] for call in confirmed["advisor"]["attempts"]] == ["invalid_response", "accepted"]
        assert confirmed["advisor"]["attempts"][0]["fallback_reason"] == "schema_validation_failed"
        contract = confirmed["diagnostics"][0]["contract"]
        assert contract["confidence"] == "low"
        assert contract["provider"]["requested_model"] == "fixture-requested"
        assert contract["provider"]["served_model"] is None
    assert len(forged.calls) == len(valid.calls) == 1
    for prompt in (*abstain.calls, *forged.calls, *valid.calls):
        assert all(private not in prompt for private in
                   ("catalog.label", "test_labels.py", "test_label", "capitalize()", "'ADA'", "README.md", str(project)))
