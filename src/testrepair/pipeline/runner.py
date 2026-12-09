"""Run an experiment from a clean snapshot and preserve each attempt."""

import math
import platform
import re
import sys
from collections import Counter
from dataclasses import asdict, replace
from functools import partial
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import TYPE_CHECKING
from uuid import uuid4

from contracts.models import (
    SCHEMA_VERSION, AnalysisRecord, Analyzer, ModelSettings, RepairContext,
    RepairProposal, RunResult, TechnicalStatus,
)
from testrepair.ai.prompt_builder import build_format_correction_prompt
from testrepair.ai.response_parser import validate_proposal

from .git_diff import source_diff
from .patch_guard import NUMBERED_HUNK_REQUIRED, PatchError, apply_test_patch
from .languages import TestLanguage
from .pytest_runner import PytestRun, run_pytest
from .result_writer import save_analysis, save_result, write_json, write_text
from .scenarios import SCENARIO_ID, Scenario, load_scenario
from .workspace import write_files

if TYPE_CHECKING:
    from testrepair.persistence.benchmark import BenchmarkRecording

RETRYABLE = {
    "invalid_response",
    "provider_error",
    "patch_rejected",
    "tests_failed",
    "timeout",
}
NUMBERED_HUNK_WITH_COUNTS = re.compile(r"@@ -[0-9]{1,9},[0-9]{1,9} \+[0-9]{1,9},[0-9]{1,9} @@")


def _ai_backend(
    context: RepairContext, settings: ModelSettings, *,
    format_prompt: str | None = None,
) -> AnalysisRecord:
    try:
        module = import_module("testrepair.ai.service")
        analyze = module.analyze
    except (ImportError, AttributeError):
        return AnalysisRecord(
            error="AI backend unavailable. Integrate testrepair.ai.service.analyze or use simulated mode.",
            error_kind="provider_error", retryable=False,
        )
    if format_prompt is not None:
        return analyze(context, settings, format_prompt=format_prompt)
    return analyze(context, settings)


def _validate_proposal(proposal: RepairProposal, scenario_id: str) -> None:
    if not isinstance(proposal, RepairProposal):
        raise ValueError("Expected RepairProposal from the AI adapter")
    data = asdict(proposal)
    if isinstance(data["missing_information"], tuple):
        data["missing_information"] = list(data["missing_information"])
    validate_proposal(data, scenario_id)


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


def _correct_patch_format(
    initial: AnalysisRecord, context: RepairContext, settings: ModelSettings,
    workspace: Path, allowed: frozenset[str], evidence: Path, language: TestLanguage,
    recording: "BenchmarkRecording | None",
) -> tuple[str | None, AnalysisRecord | None] | None:
    proposal = initial.proposal
    if proposal is None or proposal.patch is None:
        return None
    original_lines = proposal.patch.replace("\r\n", "\n").rstrip("\n").split("\n")
    paths = {line.removeprefix("--- a/") for line in original_lines if line.startswith("--- a/")}
    if "@@" not in original_lines or not paths or not paths <= allowed:
        return None
    test_files = tuple(file for file in context.test_files if file.path in paths)

    directory = evidence / "format-correction"
    directory.mkdir()
    analyze = partial(_ai_backend, format_prompt=build_format_correction_prompt(proposal, test_files))
    correction, status, error = _analyze(analyze, context, settings)
    save_analysis(directory, settings, context, correction, error)
    if recording is not None:
        recording.analysis_result(context, settings, correction, error, task="format_correction")

    applied = None
    try:
        if status is not None or correction is None or correction.proposal is None:
            raise PatchError(error or "Format correction returned no proposal")
        candidate = correction.proposal
        if candidate.patch is not None:
            write_text(directory / "proposal.diff", candidate.patch)
        if replace(candidate, patch=proposal.patch) != proposal:
            raise PatchError("Format correction changed proposal fields outside the patch")
        if candidate.patch is None:
            raise PatchError("Format correction returned no patch")
        corrected_lines = candidate.patch.replace("\r\n", "\n").rstrip("\n").split("\n")
        if len(corrected_lines) != len(original_lines) or not all(
            NUMBERED_HUNK_WITH_COUNTS.fullmatch(after) if before == "@@" else before == after
            for before, after in zip(original_lines, corrected_lines)
        ):
            raise PatchError("Format correction must change only bare hunk headers and include both counts")
        applied = apply_test_patch(candidate.patch, workspace, allowed, language=language)
    except (PatchError, OSError, SubprocessError) as exc:
        error = str(exc)
    write_json(directory / "validation.json", {
        "initial_error": NUMBERED_HUNK_REQUIRED,
        "accepted": applied is not None,
        "error": error,
    })
    return applied, correction


def _execute_tests(
    scenario: Scenario, workspace: Path, evidence: Path, timeout: float,
    recording: "BenchmarkRecording | None", phase: str, attempt: int = 1,
) -> PytestRun:
    if recording is None:
        return scenario.language.run_tests(workspace, evidence, timeout)
    report = run_pytest(workspace, evidence, timeout, junit_xml=True)
    recording.execution(report, evidence, phase, attempt)
    return report


def _attempt(
    scenario: Scenario, diff: str, run_directory: Path, attempt: int,
    settings: ModelSettings, analyze: Analyzer, pytest_timeout: float,
    recording: "BenchmarkRecording | None",
) -> tuple[RunResult, bool]:
    started = perf_counter()
    evidence = run_directory / f"attempt-{attempt}"
    evidence.mkdir()
    stage = "pytest_before"
    before = after = None
    diagnosis = patch_path = applied_patch_path = None
    analysis = correction = None
    format_attempted = False

    def finish(status: TechnicalStatus, error: str | None = None) -> tuple[RunResult, bool]:
        token_usage = analysis.token_usage if analysis else None
        cost = analysis.cost if analysis else None
        if correction is not None:
            totals = Counter(token_usage or {})
            totals.update(correction.token_usage or {})
            token_usage = dict(totals) or None
            if correction.cost is not None:
                cost = (cost or 0) + correction.cost
        result = RunResult(
            schema_version=SCHEMA_VERSION, run_id=run_directory.name,
            scenario_id=scenario.scenario_id, prompt_variant=settings.prompt_variant,
            model_id=settings.model_id, attempt=attempt, diagnosis=diagnosis,
            technical_status=status, stage=stage,
            before_summary=before.summary if before else None,
            after_summary=after.summary if after else None,
            patch_path=patch_path, log_path=f"attempt-{attempt}/attempt.json",
            duration_seconds=round(perf_counter() - started, 6),
            token_usage=token_usage, cost=cost, error=error,
            applied_patch_path=applied_patch_path,
        )
        retry = not format_attempted and status in RETRYABLE and (analysis is None or analysis.retryable is not False)
        return result, retry and (status != "timeout" or stage == "analysis")

    files = scenario.after_files + scenario.test_files
    try:
        with TemporaryDirectory(prefix="testrepair-before-") as temp:
            workspace = Path(temp)
            write_files(workspace, files)
            before = _execute_tests(scenario, workspace, evidence / "before", pytest_timeout,
                                    recording, "head", attempt)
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
        if recording is not None:
            recording.analysis_result(context, settings, analysis, error)
        if status is not None:
            return finish(status, error)

        proposal = analysis.proposal
        diagnosis = proposal.diagnosis
        if proposal.patch is None:
            return finish("no_patch")

        stage = "patch"
        write_text(evidence / "proposal.diff", proposal.patch)
        patch_path = f"attempt-{attempt}/proposal.diff"
        with TemporaryDirectory(prefix="testrepair-patched-") as temp:
            workspace = Path(temp)
            write_files(workspace, files)
            try:
                applied = apply_test_patch(
                    proposal.patch, workspace, scenario.allowed_test_files, language=scenario.language,
                )
            except PatchError as exc:
                initial_error = str(exc)
                if (
                    initial_error != NUMBERED_HUNK_REQUIRED or attempt != 1
                    or settings.prompt_variant != "P1" or analyze is not _ai_backend
                ):
                    return finish("patch_rejected", initial_error)
                response = _correct_patch_format(
                    analysis, context, settings, workspace, scenario.allowed_test_files, evidence,
                    scenario.language, recording,
                )
                if response is None:
                    return finish("patch_rejected", initial_error)
                format_attempted = True
                applied, correction = response
                if applied is None:
                    return finish("patch_rejected", initial_error)
            write_text(evidence / "applied.diff", applied)
            applied_patch_path = f"attempt-{attempt}/applied.diff"
            stage = "pytest_after"
            after = _execute_tests(scenario, workspace, evidence / "after", pytest_timeout,
                                   recording, "validation", attempt)
        if status := _pytest_status(after):
            return finish(status, after.error)
        if after.summary.skipped > before.summary.skipped or (
            before.collected and set(after.collected) != set(before.collected)
            and before.summary.exit_code == 1
        ):
            return finish("patch_rejected", "The patched suite skipped tests or changed collection")
        return finish("tests_passed" if after.passed else "tests_failed")
    except (OSError, RuntimeError, ValueError, SubprocessError) as exc:
        return finish("technical_error", str(exc))


def run_scenario(
    scenario_path: Path, settings: ModelSettings, *, analyze: Analyzer | None = None,
    results_root: Path = Path("results"), pytest_timeout: float = 30.0,
    max_attempts: int = 2,
    recording: "BenchmarkRecording | None" = None,
) -> RunResult:
    if max_attempts not in (1, 2):
        raise ValueError("max_attempts must be 1 or 2")
    if not math.isfinite(pytest_timeout) or pytest_timeout <= 0:
        raise ValueError("pytest_timeout must be positive and finite")
    scenario = load_scenario(scenario_path)
    run_id = recording.start(scenario_path, scenario, {
        "operation": "run", "backend": recording.backend, "model_settings": asdict(settings),
        "pytest_timeout": pytest_timeout, "max_attempts": max_attempts,
    }) if recording is not None else uuid4().hex
    run_directory = results_root / run_id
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
        "language": scenario.language.name, "toolchain": scenario.language.environment(),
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
    write_text(run_directory / "code.diff", diff)

    if recording is not None:
        with TemporaryDirectory(prefix="testrepair-base-") as temp:
            workspace = Path(temp)
            write_files(workspace, scenario.before_files + scenario.test_files)
            _execute_tests(scenario, workspace, run_directory / "base", pytest_timeout, recording, "base")

    analyzer = analyze if analyze is not None else _ai_backend
    for attempt in range(1, max_attempts + 1):
        result, retry = _attempt(scenario, diff, run_directory, attempt, settings, analyzer, pytest_timeout, recording)
        attempt_directory = run_directory / f"attempt-{attempt}"
        log = {
            "stage": result.stage, "status": result.technical_status, "error": result.error,
            "analysis": "analysis.json" if (attempt_directory / "analysis.json").is_file() else None,
            "pytest_before": "before/" if (attempt_directory / "before").is_dir() else None,
            "pytest_after": "after/" if (attempt_directory / "after").is_dir() else None,
            "applied_patch": "applied.diff" if result.applied_patch_path else None,
        }
        if (attempt_directory / "format-correction/validation.json").is_file():
            log["format_correction"] = "format-correction/validation.json"
        write_json(attempt_directory / "attempt.json", log)
        save_result(run_directory, attempt_directory, result)
        if recording is not None:
            recording.attempt_result(result, attempt_directory)
        if not retry:
            break
    return result


def list_scenarios(root: Path) -> list[Path]:
    scenarios = sorted(path for path in root.iterdir() if SCENARIO_ID.fullmatch(path.name))
    if not scenarios:
        raise ValueError(f"No scenarios found in {root}")
    return scenarios


def verify_scenario(
    path: Path, pytest_timeout: float, *, recording: "BenchmarkRecording | None" = None,
) -> tuple[PytestRun, PytestRun]:
    scenario = load_scenario(path)
    if recording is not None:
        recording.start(path, scenario, {"operation": "verify", "pytest_timeout": pytest_timeout})
    reports = []
    with TemporaryDirectory(prefix="testrepair-verify-") as temp:
        root = Path(temp)
        for name, phase, sources in (
            ("before", "base", scenario.before_files), ("after", "head", scenario.after_files),
        ):
            workspace = root / name
            write_files(workspace, sources + scenario.test_files)
            reports.append(_execute_tests(scenario, workspace, root / f"{name}-reports", pytest_timeout,
                                          recording, phase))
    return reports[0], reports[1]
