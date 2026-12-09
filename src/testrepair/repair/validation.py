"""Validate an approved edit with independent compilation and test copies."""

import math
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from testrepair.analysis.java_evidence import java_case_identity
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.control import progress
from testrepair.pipeline.external_junit import JavaTestRequest
from testrepair.pipeline.external_runner import ExternalTestRunner, execution_redactor
from testrepair.pipeline.workspace import ControlledWorkspace, workspace_fingerprint

from .application import RepairPlan, applied_workspace, load_plan
from .generator import read_editable_file

_COMPLETED = {"passed", "failed"}
_FAILED = {"failed", "error"}


def _key(test: dict) -> tuple:
    if test.get("details", {}).get("report_kind"):
        return java_case_identity(test)
    return test.get("classname") or "", test["name"]


def _results(tests: list[dict]) -> tuple[dict, bool]:
    counts = Counter(map(_key, tests))
    return {_key(test): test["status"] for test in tests if counts[_key(test)] == 1}, all(count == 1 for count in counts.values())


def _display(key: tuple) -> str:
    cls, name, *provenance = key
    label = f"{cls}::{name}" if cls else name
    return f"[{provenance[0]} {provenance[1]}] {label}" if provenance else label


def _comparison(plan: RepairPlan, targeted: dict, full: dict) -> dict:
    original = plan.execution["test_cases"]
    before, unique_before = _results(original)
    after, unique_after = _results(full["cases"])
    targeted_status, unique_targeted = _results(targeted["cases"])
    target_case = next((test for test in original if test["id"] == plan.target.test_result_id), None)
    failures = {key for key, status in before.items() if status in _FAILED}
    unresolved = {key for key in failures if after.get(key) != "passed"} if full["status"] in _COMPLETED else set()
    regressions = set()
    if full["status"] in _COMPLETED:
        regressions = {
            key for key, status in after.items()
            if (status in _FAILED and before.get(key) not in _FAILED)
            or (status == "skipped" and before.get(key) == "passed")
        }
        regressions.update(key for key, status in before.items() if key not in after and status == "passed")
    limits = []
    if plan.inputs.test_selection is not None:
        limits.append("The recorded pre-patch execution used a test selection.")
    if full["status"] not in _COMPLETED:
        limits.append("The full suite did not produce comparable results.")
    elif before.keys() != after.keys():
        limits.append("The sets of recorded test identifiers differ.")
    if not (unique_before and unique_after and unique_targeted):
        limits.append("Some test identities are ambiguous.")
    java = plan.inputs.java
    if java:
        runtime = (java.java_version, java.build_tool, java.launcher)
        fields = ("java_version", "build_tool", "launcher")
        label = "Java version or build tool"
    else:
        runtime = (plan.inputs.python_version, plan.inputs.pytest_version)
        fields = ("python_version", "pytest_version")
        label = "Python or pytest version"
    if not all(runtime) or any(
        tuple(stage.get("environment", {}).get(key) for key in fields) != runtime
        for stage in (targeted, full) if stage["status"] in _COMPLETED
    ):
        limits.append(f"The {label} could not be matched to the baseline.")
    if any(stage["status"] in _COMPLETED and not stage.get("patched_file_unchanged", False) for stage in (targeted, full)):
        limits.append("The patched file changed during test execution.")
    target_passed = bool(
        target_case and targeted["status"] == "passed" and targeted_status.get(_key(target_case)) == "passed"
    )
    return {
        "before": [{"test": _display(key), "status": status} for key, status in sorted(before.items())],
        "after": [{"test": _display(key), "status": status} for key, status in sorted(after.items())],
        "original_failures": sorted(map(_display, failures)),
        "unresolved_failures": sorted(map(_display, unresolved)),
        "original_failures_resolved": (not unresolved) if full["status"] in _COMPLETED else None,
        "target_passed": target_passed, "regressions": sorted(map(_display, regressions)),
        "conclusive": not limits and targeted["status"] in _COMPLETED, "limitations": limits,
    }


def _not_run(reason: str) -> dict:
    return {"status": "not_run", "execution_id": None, "cases": [], "error": reason}


def _original_fingerprint(path: Path) -> str | None:
    try:
        return workspace_fingerprint(path)
    except (OSError, ValueError, RuntimeError):
        return None


def validate_patch(store: AnalysisStore, patch: dict, *, timeout: float, trust_project: bool) -> dict:
    if not trust_project:
        raise ValueError("Validation runs trusted project code with your account's permissions. Pass --trust-project to authorize it.")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("The validation timeout must be positive and finite.")
    if (patch["review_status"], patch["application_status"]) != ("approved", "applied"):
        raise ValueError("Apply the approved patch before validation.")
    plan = load_plan(store, patch)
    initial = perf_counter()
    targeted, full = _not_run("Targeted validation did not start."), _not_run("The full suite did not start.")
    compilation = _not_run("Compilation did not start.")
    java = plan.inputs.java if plan.target.is_java else None
    original = Path(plan.analysis["project"]["local_path"])
    original_before = None
    status = "not_run"
    error = None
    try:
        applied = applied_workspace(store.directory, patch)
        expected = patch["details"]["application"]["workspace_sha256"]
        python, java_home = None, None
        if java:
            if not java.java_home or not (java_home := Path(java.java_home)).is_absolute() or not java.build_tool:
                raise ValueError("The recorded Java toolchain is unavailable.")
            original_before = _original_fingerprint(original)
        elif not plan.inputs.interpreter or not (python := Path(plan.inputs.interpreter)).is_absolute():
            raise ValueError("The recorded interpreter is unavailable.")
        runner = ExternalTestRunner()
        with TemporaryDirectory(prefix="validation-", dir=applied.parent, ignore_cleanup_errors=True) as temporary:
            parent = Path(temporary).resolve()

            def execute(stage: str, selection: str | None, request: JavaTestRequest | None = None) -> dict:
                progress(stage)
                with ControlledWorkspace(applied, parent / f"{stage}-copy", default_excludes=False) as workspace:
                    if workspace_fingerprint(workspace.path) != expected:
                        raise ValueError("The validation copy differs from the applied snapshot.")
                    remaining = timeout - (perf_counter() - initial)
                    if remaining <= 0:
                        return _not_run("The validation deadline elapsed before this stage.")
                    result = runner.validation_stage(
                        store, patch["analysis_id"], workspace=workspace, folder=parent / stage,
                        python=python, selection=selection, timeout=remaining, original=original,
                        java=request, java_home=java_home, build_tool=java.build_tool if java else None,
                    )
                    try:
                        observed = read_editable_file(workspace.path, plan.target.excerpt.file,
                                                      extension=".java" if java else ".py").original_sha256
                    except (OSError, ValueError):
                        observed = None
                    return result | {"patched_file_unchanged": observed == patch["details"]["after_sha256"]}

            ready = True
            if java:
                compilation = execute("compilation", None, JavaTestRequest(compile_only=True))
                ready = compilation["status"] == "passed" and compilation.get("patched_file_unchanged", False)
            if ready:
                targeted = execute("targeted", plan.target.node_id, JavaTestRequest(
                    plan.target.node_id, plan.target.java_module, plan.target.java_integration,
                ) if java else None)
                if targeted["status"] in _COMPLETED:
                    full = execute("full", None, JavaTestRequest(integration=java.integration_tests) if java else None)
                    status = full["status"] if full["status"] != "not_run" else "timeout"
                else:
                    full = _not_run("Targeted validation did not reach test completion.")
                    status = targeted["status"] if targeted["status"] != "not_run" else "timeout"
            else:
                status = {"passed": "environment_error", "not_run": "timeout"}.get(compilation["status"], compilation["status"])
                error = compilation.get("error") or "The compiled file changed during validation."
    except KeyboardInterrupt:
        status, error = "cancelled", "Validation was interrupted."
    except (OSError, ValueError, RuntimeError) as exc:
        status = "environment_error" if targeted["execution_id"] is not None else "not_run"
        error = execution_redactor().text(str(exc))
    comparison = _comparison(plan, targeted, full)
    original_integrity = None
    if java:
        original_after = _original_fingerprint(original)
        original_integrity = "unverified" if not original_before or not original_after else (
            "unchanged" if original_before == original_after else "changed"
        )
        if original_integrity != "unchanged":
            comparison["limitations"].append("Original Java project integrity could not be established.")
            comparison["conclusive"] = False
    if status == "passed" and (
        not comparison["conclusive"] or not comparison["target_passed"]
        or not comparison["original_failures_resolved"] or comparison["regressions"]
    ):
        status = "failed"
        error = "The saved evidence does not establish a full, regression-free repair."
    details = {
        "targeted": targeted, "full": full, "comparison": comparison,
        "baseline_execution_id": plan.execution["id"], "duration_seconds": perf_counter() - initial,
        "isolation": "trusted_workspace_copy",
    }
    if java:
        outcome = (
            "compilation_failed" if compilation.get("error_kind") == "compilation_error" else
            "regression_detected" if comparison["regressions"] else
            "validated" if status == "passed" else
            status if status in {"timeout", "cancelled", "environment_error"} else
            "incomplete" if not comparison["conclusive"] else "test_failures"
        )
        details.update(compilation=compilation, outcome=outcome, original_integrity=original_integrity)
    full_executed = full["status"] in _COMPLETED if java else bool(full.get("execution"))
    if status != "passed":
        error = error or (targeted.get("error") if targeted["status"] not in _COMPLETED else full.get("error"))
    validation_id = store.record_validation(
        patch["analysis_id"], patch_id=patch["id"], status=status,
        execution_id=full["execution_id"] or targeted["execution_id"] or compilation["execution_id"],
        targeted_tests=[plan.target.node_id],
        full_suite_executed=full_executed, regressions=comparison["regressions"], error=error, details=details,
    )
    return {
        "id": validation_id, "patch_id": patch["id"], "status": status, "full_suite_executed": full_executed,
        "error": error, **details,
    }
