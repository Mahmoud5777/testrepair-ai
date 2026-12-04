"""Run an experiment from a clean snapshot and preserve each attempt."""

import math
import platform
import sys
from dataclasses import asdict
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from contracts.models import (
    SCHEMA_VERSION, AnalysisRecord, Analyzer, ModelSettings, RepairContext,
    RepairProposal, RunResult, TechnicalStatus,
)

from .git_diff import source_diff
from .patch_guard import PatchError, apply_test_patch
from .pytest_runner import PytestRun, run_pytest
from .result_writer import save_analysis, save_result, write_json
from .scenarios import SCENARIO_ID, Scenario, load_scenario
from .workspace import write_files

RETRYABLE = {
    "invalid_response", "provider_error", "patch_rejected", "tests_failed", "timeout",
}


def _ai_backend(context: RepairContext, settings: ModelSettings) -> AnalysisRecord:
    try:
        module = import_module("testrepair.ai.service")
        analyze = module.analyze
    except (ImportError, AttributeError):
        return AnalysisRecord(
            error="AI backend unavailable. Integrate testrepair.ai.service.analyze or use simulated mode.",
            error_kind="provider_error",
        )
    return analyze(context, settings)


def _validate_proposal(proposal: RepairProposal, scenario_id: str) -> None:
    if not isinstance(proposal, RepairProposal):
        raise ValueError("Expected RepairProposal from the AI adapter")
    if proposal.schema_version != SCHEMA_VERSION or proposal.scenario_id != scenario_id:
        raise ValueError("Proposal schema version or scenario does not match this run")
    if proposal.diagnosis not in {"test_obsolete", "bug_probable", "incertain"}:
        raise ValueError("Unknown proposal diagnosis")
    if not isinstance(proposal.justification, str) or not proposal.justification.strip():
        raise ValueError("Proposal justification is required")
    if not isinstance(proposal.missing_information, (list, tuple)) or any(
        not isinstance(item, str) for item in proposal.missing_information
    ):
        raise ValueError("missing_information must contain strings")
    if proposal.patch is not None and (
        proposal.diagnosis != "test_obsolete"
        or not isinstance(proposal.patch, str)
        or not proposal.patch.strip()
    ):
        raise ValueError("A patch must be nonempty text with diagnosis test_obsolete")


def _analyze(
    analyze: Analyzer, context: RepairContext, settings: ModelSettings,
) -> tuple[AnalysisRecord | None, TechnicalStatus | None, str | None]:
    try:
        record = analyze(context, settings)
    except TimeoutError:
        return None, "timeout", "AI backend exceeded its configured deadline"
    except Exception as exc:
        return None, "provider_error", f"AI backend raised {type(exc).__name__}"
    if not isinstance(record, AnalysisRecord):
        return None, "invalid_response", "Expected AnalysisRecord from the AI adapter"
    if record.error is not None:
        return record, record.error_kind or "provider_error", record.error
    if record.proposal is None:
        return record, "invalid_response", "AI backend returned no proposal"
    try:
        _validate_proposal(record.proposal, context.scenario_id)
    except ValueError as exc:
        return record, "invalid_response", str(exc)
    return record, None, None


def _pytest_status(report: PytestRun) -> TechnicalStatus | None:
    if report.timed_out:
        return "timeout"
    if report.error:
        return "technical_error"
    return None


def _attempt(
    scenario: Scenario, diff: str, run_directory: Path, attempt: int,
    settings: ModelSettings, analyze: Analyzer, pytest_timeout: float,
) -> RunResult:
    started = perf_counter()
    evidence = run_directory / f"attempt-{attempt}"
    evidence.mkdir()
    stage = "pytest_before"
    before = after = None
    diagnosis = patch_path = None
    analysis = None

    def finish(status: TechnicalStatus, error: str | None = None) -> RunResult:
        return RunResult(
            schema_version=SCHEMA_VERSION, run_id=run_directory.name,
            scenario_id=scenario.scenario_id, prompt_variant=settings.prompt_variant,
            model_id=settings.model_id, attempt=attempt, diagnosis=diagnosis,
            technical_status=status, stage=stage,
            before_summary=before.summary if before else None,
            after_summary=after.summary if after else None,
            patch_path=patch_path, log_path=f"attempt-{attempt}/attempt.json",
            duration_seconds=round(perf_counter() - started, 6),
            token_usage=analysis.token_usage if analysis else None,
            cost=analysis.cost if analysis else None, error=error,
        )

    files = scenario.after_files + scenario.test_files
    try:
        with TemporaryDirectory(prefix="testrepair-before-") as temp:
            workspace = Path(temp)
            write_files(workspace, files)
            before = run_pytest(workspace, evidence / "before", pytest_timeout)
        if status := _pytest_status(before):
            return finish(status, before.error)
        if before.passed:
            return finish("no_failure")

        stage = "analysis"
        context = RepairContext(
            SCHEMA_VERSION, run_directory.name, scenario.scenario_id, scenario.requirements,
            scenario.after_files, scenario.test_files, before.failures, diff, attempt,
        )
        analysis, status, error = _analyze(analyze, context, settings)
        save_analysis(evidence, settings, context, analysis, error)
        if status is not None:
            return finish(status, error)

        proposal = analysis.proposal
        diagnosis = proposal.diagnosis
        if proposal.patch is None:
            return finish("no_patch")

        stage = "patch"
        (evidence / "proposal.diff").write_text(proposal.patch, encoding="utf-8", newline="\n")
        patch_path = f"attempt-{attempt}/proposal.diff"
        with TemporaryDirectory(prefix="testrepair-patched-") as temp:
            workspace = Path(temp)
            write_files(workspace, files)
            try:
                apply_test_patch(proposal.patch, workspace, scenario.allowed_test_files)
            except PatchError as exc:
                return finish("patch_rejected", str(exc))
            stage = "pytest_after"
            after = run_pytest(workspace, evidence / "after", pytest_timeout)
        if status := _pytest_status(after):
            return finish(status, after.error)
        if after.summary.skipped > before.summary.skipped:
            return finish("patch_rejected", "The patched suite skipped additional tests")
        return finish("tests_passed" if after.passed else "tests_failed")
    except (OSError, RuntimeError, ValueError, SubprocessError) as exc:
        return finish("technical_error", str(exc))


def run_scenario(
    scenario_path: Path, settings: ModelSettings, *, analyze: Analyzer | None = None,
    results_root: Path = Path("results"), pytest_timeout: float = 30.0,
    max_attempts: int = 2,
) -> RunResult:
    if max_attempts not in (1, 2):
        raise ValueError("max_attempts must be 1 or 2")
    if not math.isfinite(pytest_timeout) or pytest_timeout <= 0:
        raise ValueError("pytest_timeout must be positive and finite")
    scenario = load_scenario(scenario_path)
    run_directory = results_root / uuid4().hex
    run_directory.mkdir(parents=True)
    fingerprints = {
        group: {
            file.path: sha256(file.content.encode("utf-8")).hexdigest() for file in files
        }
        for group, files in (
            ("before", scenario.before_files), ("after", scenario.after_files),
            ("tests", scenario.test_files),
        )
    }
    write_json(run_directory / "environment.json", {
        "python": platform.python_version(), "pytest": version("pytest"), "platform": sys.platform,
        "scenario_id": scenario.scenario_id, "max_attempts": max_attempts,
        "pytest_timeout": pytest_timeout, "model_settings": asdict(settings),
        "source_sha256": fingerprints,
        "requirements_sha256": sha256(scenario.requirements.encode("utf-8")).hexdigest(),
    })
    started = perf_counter()
    try:
        diff = source_diff(scenario)
    except (OSError, RuntimeError, SubprocessError) as exc:
        error = str(exc)
        attempt = run_directory / "attempt-1"
        attempt.mkdir()
        write_json(attempt / "attempt.json", {"stage": "git_diff", "status": "technical_error", "error": error})
        result = RunResult(
            SCHEMA_VERSION, run_directory.name, scenario.scenario_id, settings.prompt_variant,
            settings.model_id, 1, None, "technical_error", "git_diff", None, None, None,
            "attempt-1/attempt.json", round(perf_counter() - started, 6), None, None, error,
        )
        save_result(run_directory, attempt, result)
        return result
    (run_directory / "code.diff").write_text(diff, encoding="utf-8", newline="\n")

    analyzer = analyze if analyze is not None else _ai_backend
    for attempt in range(1, max_attempts + 1):
        result = _attempt(scenario, diff, run_directory, attempt, settings, analyzer, pytest_timeout)
        attempt_directory = run_directory / f"attempt-{attempt}"
        write_json(attempt_directory / "attempt.json", {
            "stage": result.stage, "status": result.technical_status, "error": result.error,
            "analysis": "analysis.json" if (attempt_directory / "analysis.json").is_file() else None,
            "pytest_before": "before/" if (attempt_directory / "before").is_dir() else None,
            "pytest_after": "after/" if (attempt_directory / "after").is_dir() else None,
        })
        save_result(run_directory, attempt_directory, result)
        if result.technical_status not in RETRYABLE or (
            result.technical_status == "timeout" and result.stage == "pytest_before"
        ):
            break
    return result


def list_scenarios(root: Path) -> list[Path]:
    scenarios = sorted(path for path in root.iterdir() if SCENARIO_ID.fullmatch(path.name))
    if not scenarios:
        raise ValueError(f"No scenarios found in {root}")
    return scenarios


def verify_scenario(path: Path, pytest_timeout: float) -> tuple[PytestRun, PytestRun]:
    scenario = load_scenario(path)
    reports = []
    with TemporaryDirectory(prefix="testrepair-verify-") as temp:
        root = Path(temp)
        for name, sources in (("before", scenario.before_files), ("after", scenario.after_files)):
            workspace = root / name
            write_files(workspace, sources + scenario.test_files)
            reports.append(run_pytest(workspace, root / f"{name}-reports", pytest_timeout))
    return reports[0], reports[1]
