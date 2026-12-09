"""Compare recorded test observations using the Git and requirement snapshots."""

from collections import Counter
from dataclasses import asdict

from testrepair.persistence import AnalysisStore

from .diagnostic_inputs import DiagnosticInputs, SavedInputs, load_inputs
from .java_evidence import java_case_identity

_MAX_OBSERVATIONS = 200
_TEST_OUTCOMES = {"passed", "failed"}
COMPARISON_LIMITATIONS = {
    "comparison_evidence_unavailable": "Les preuves de comparaison enregistrées sont absentes ou invérifiables.",
    "missing_git_history": "Deux références Git historiques ne sont pas disponibles pour cette exécution.",
    "missing_base_execution": "Aucune exécution de référence n’a été associée à cette exécution.",
    "dirty_working_tree": "Une exécution a utilisé des fichiers de travail modifiés ou non suivis.",
    "unverified_workspace": "Le mode d’exécution ne fournit pas deux copies contrôlées avec état Git connu.",
    "reference_mismatch": "Les références observées lors des exécutions diffèrent de celles du diff enregistré.",
    "different_test_contexts": "La sélection, la configuration de copie ou les versions d’exécution diffèrent ou sont inconnues.",
    "incomplete_test_execution": "Une exécution s’est terminée avant de produire un résultat de test comparable.",
    "no_comparable_tests": "Aucun résultat de test individuel commun et unique n’est disponible pour les deux exécutions.",
}


def _unavailable(reason: str) -> dict:
    return {"status": "unavailable", "reason": reason}


def _baseline(analysis: dict, head_analysis: dict) -> dict | None:
    phase = "base" if analysis["id"] == head_analysis["id"] else "head"
    return next((item for item in reversed(analysis["test_executions"]) if item["phase"] == phase), None)


def _reference(analysis: dict, execution: dict, inputs: SavedInputs) -> dict:
    return {
        "analysis_id": analysis["id"], "execution_id": execution["id"], "commit": inputs.data.commit,
        "working_tree_status": inputs.data.working_tree_status, "workspace_mode": inputs.data.workspace_mode,
        "inputs_artifact_id": inputs.artifact_id,
    }


def _test_name(test: dict) -> tuple:
    if test.get("details", {}).get("report_kind"):
        return java_case_identity(test)
    return test["classname"], test["name"]


def _tests(execution: dict) -> dict[tuple, dict]:
    counts = Counter(map(_test_name, execution["test_cases"]))
    return {
        _test_name(test): test for test in execution["test_cases"]
        if counts[_test_name(test)] == 1 and test["status"] in _TEST_OUTCOMES
    }


def _requirements_changes(base: DiagnosticInputs, head: DiagnosticInputs) -> dict | None:
    if (
        base.requirements is None or head.requirements is None
        or set(base.requirements_globs) != set(head.requirements_globs)
    ):
        return None
    old = {item.id: asdict(item) for item in base.requirements.items}
    current = {item.id: asdict(item) for item in head.requirements.items}
    return {
        "added": [item for key, item in current.items() if key not in old],
        "removed": [item for key, item in old.items() if key not in current],
    }


def _context(inputs: DiagnosticInputs) -> tuple:
    java = inputs.java
    return (
        inputs.test_selection, inputs.default_excludes, frozenset(inputs.exclude_patterns),
        inputs.interpreter, inputs.python_version, inputs.pytest_version,
        (java.build_tool, java.java_home, java.java_version, java.launcher, java.module, java.integration_tests) if java else None,
    )


def compare_executions(
    store: AnalysisStore, analysis: dict, execution: dict, inputs: SavedInputs | None,
    *, base_analysis_id: str | None = None,
) -> dict:
    base_analysis = (
        analysis if base_analysis_id in {None, analysis["id"]} else store.get_analysis(base_analysis_id)
    )
    if base_analysis["project_id"] != analysis["project_id"] or base_analysis["origin"] != "external":
        raise ValueError("The baseline must belong to the same external project.")
    if inputs is None:
        return _unavailable("comparison_evidence_unavailable")
    head = inputs.data
    if head.working_tree_status == "dirty":
        return _unavailable("dirty_working_tree")
    if head.commit is None or (head.diff is not None and head.diff.base_ref is None):
        return _unavailable("missing_git_history")
    if head.workspace_mode != "copy" or head.working_tree_status != "clean":
        return _unavailable("unverified_workspace")
    base_execution = _baseline(base_analysis, analysis)
    if base_execution is None:
        return _unavailable("missing_base_execution")
    if (
        head.diff is None or head.diff.status != "available"
        or base_execution["framework"] != execution["framework"] or execution["phase"] != "head"
    ):
        return _unavailable("comparison_evidence_unavailable")
    base_input = load_inputs(store, base_analysis, base_execution)
    if base_input is None:
        return _unavailable("comparison_evidence_unavailable")
    base = base_input.data
    if base.working_tree_status == "dirty":
        return _unavailable("dirty_working_tree")
    if base.workspace_mode != "copy" or base.working_tree_status != "clean":
        return _unavailable("unverified_workspace")
    if (
        base.commit is None or base.commit == head.commit
        or (base.commit, head.commit) != (head.diff.base_ref, head.diff.head_ref)
    ):
        return _unavailable("reference_mismatch")
    if not {base_execution["status"], execution["status"]} <= _TEST_OUTCOMES:
        return _unavailable("incomplete_test_execution")
    runtime = (head.java.java_home, head.java.java_version, head.java.build_tool) if head.java else (
        head.interpreter, head.python_version, head.pytest_version,
    )
    if not all(runtime) or _context(base) != _context(head):
        return _unavailable("different_test_contexts")
    base_tests, head_tests = _tests(base_execution), _tests(execution)
    comparable = [(base_tests[name], test) for name, test in head_tests.items() if name in base_tests]
    if not comparable:
        return _unavailable("no_comparable_tests")
    comparable.sort(key=lambda pair: (pair[0]["status"] == pair[1]["status"], pair[1]["id"]))
    transitions = Counter(f"{old['status']}_to_{current['status']}" for old, current in comparable)
    return {
        "status": "available", "reason": None,
        "base": _reference(base_analysis, base_execution, base_input),
        "head": _reference(analysis, execution, inputs),
        "diff": asdict(head.diff), "requirements_changes": _requirements_changes(base, head),
        "comparable_count": len(comparable), "transitions": dict(transitions),
        "omitted_observations": max(0, len(comparable) - _MAX_OBSERVATIONS),
        "observations": [
            {"id": f"cmp-{old['id']}-{current['id']}", "name": current["name"], "classname": current["classname"],
             "base_result_id": old["id"], "head_result_id": current["id"],
             "base_status": old["status"], "head_status": current["status"]}
            for old, current in comparable[:_MAX_OBSERVATIONS]
        ],
    }
