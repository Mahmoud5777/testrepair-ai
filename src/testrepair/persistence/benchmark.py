"""Record actual pytest benchmark activity without changing the v1 result contract."""

import re
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree

from .junit import junit_cases
from .store import AnalysisStore

if TYPE_CHECKING:
    from contracts.models import AnalysisRecord, ModelSettings, RepairContext, RunResult
    from testrepair.pipeline.pytest_runner import PytestRun
    from testrepair.pipeline.scenarios import Scenario


class BenchmarkRecording:
    def __init__(self, store: AnalysisStore, backend: str) -> None:
        self.store = store
        self.backend = backend
        self.analysis_id: str | None = None
        self.validation_executions: dict[int, int] = {}

    def __enter__(self) -> "BenchmarkRecording":
        return self

    def __exit__(self, exc_type, exc, _traceback) -> None:
        if exc is not None and self.analysis_id is not None:
            status = "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed"
            self.store.update_analysis(self.analysis_id, status=status, error=str(exc) or exc_type.__name__)

    def start(self, path: Path, scenario: "Scenario", options: dict) -> str:
        if scenario.language.name != "python":
            raise ValueError("Benchmark persistence currently supports pytest scenarios.")
        self.analysis_id = self.store.create_analysis(
            path, name=scenario.scenario_id, origin="benchmark", status="running",
            language="python", framework="pytest", options=options,
        )
        return self.analysis_id

    def execution(self, run: "PytestRun", evidence: Path, phase: str, attempt: int) -> None:
        error = run.error
        if run.timed_out:
            status = "timeout"
        elif error:
            status = "environment_error"
        else:
            status = "passed" if run.passed else "failed"
        try:
            xml_path = evidence / "junit.xml"
            cases = junit_cases(ElementTree.parse(xml_path).getroot()) if xml_path.is_file() else []
        except (ElementTree.ParseError, KeyError, ValueError):
            cases = []
            status = "environment_error"
            error = "Could not read the JUnit test report."
        execution_id = self.store.record_execution(
            self.analysis_id, phase=phase, attempt=attempt, framework="pytest", status=status,
            cases=cases, command=run.command, exit_code=run.summary.exit_code,
            duration_seconds=run.duration_seconds, error=error,
        )
        if phase == "validation":
            self.validation_executions[attempt] = execution_id
        for name, kind, media_type in (
            ("junit.xml", "junit_xml", "application/xml"),
            ("pytest.json", "report", "application/json"),
            ("stdout.txt", "log", "text/plain"),
            ("stderr.txt", "log", "text/plain"),
        ):
            self._artifact(evidence / name, kind, media_type, execution_id=execution_id)
        if error != run.error:
            raise ValueError(error)

    def _artifact(
        self, path: Path, kind: str, media_type: str, *, execution_id: int | None = None,
        filename: str | None = None,
    ) -> str | None:
        if not path.is_file():
            return None
        return self.store.add_artifact(
            self.analysis_id, filename=filename or path.name, kind=kind, media_type=media_type,
            content=path.read_bytes().decode("utf-8", errors="replace"), execution_id=execution_id,
        )

    def _record_llm(
        self, analysis: "AnalysisRecord", requested_model: str, attempt: int, error: str | None, task: str,
    ) -> tuple[str | None, str | None]:
        metadata = analysis.provider_metadata or {}
        provider = metadata.get("provider")
        requests = metadata.get("requests")
        if self.backend != "ai" or not provider or not requests:
            return None, None
        configured_model = metadata.get("model") or requested_model
        model = metadata.get("response_model") or configured_model
        tokens = analysis.token_usage or {}
        for index, request in enumerate(requests, 1):
            last = index == len(requests)
            reason = request.get("failure_reason")
            status = "provider_error"
            if last:
                status = analysis.error_kind or ("invalid_response" if error else "completed")
            if reason == "timeout":
                status = "timeout"
            if reason is None and status != "completed":
                reason = status
            self.store.record_llm_call(
                self.analysis_id, task=task, provider=provider, model=model if last else configured_model,
                attempt=attempt, status=status, duration_seconds=request.get("duration_seconds"),
                input_tokens=tokens.get("prompt_tokens") if last else None,
                output_tokens=tokens.get("completion_tokens") if last else None,
                cost=analysis.cost if last else None,
                details={"request_index": index, "fallback_reason": reason, "requests": [
                    {key: request[key] for key in (
                        "format", "status_code", "transport_error", "request_id",
                        "retry_after_seconds", "provider_code",
                    ) if key in request}
                ]},
            )
        return provider, model

    def analysis_result(
        self, context: "RepairContext", settings: "ModelSettings", analysis: "AnalysisRecord | None",
        error: str | None, *, task: str = "diagnosis",
    ) -> None:
        if analysis is None:
            return
        provider, model = self._record_llm(analysis, settings.model_id, context.attempt, error, task)
        proposal = analysis.proposal
        if task == "diagnosis" and error is None and proposal is not None:
            category = "uncertain" if proposal.diagnosis == "incertain" else proposal.diagnosis
            self.store.record_diagnosis(
                self.analysis_id, category=category, summary=proposal.justification,
                evidence=[asdict(failure) for failure in context.failures],
                missing_information=proposal.missing_information,
                method="simulated" if self.backend == "simulated" else "llm",
                provider=provider, model=model, attempt=context.attempt,
            )

    def attempt_result(self, result: "RunResult", directory: Path) -> None:
        self._artifact(directory / "format-correction" / "proposal.diff", "patch", "text/x-diff",
                       filename="format-correction.diff")
        self._artifact(directory / "attempt.json", "log", "application/json",
                       filename=f"attempt-{result.attempt}.json")
        proposal_path = directory / "proposal.diff"
        proposed = self._artifact(proposal_path, "patch", "text/x-diff")
        if proposed is None:
            return
        applied_path = directory / "applied.diff"
        applied = self._artifact(applied_path, "patch", "text/x-diff")
        if applied:
            application_status = "applied"
            patch_path = applied_path
        else:
            application_status = "rejected" if result.technical_status == "patch_rejected" else "proposed"
            patch_path = proposal_path
        files = re.findall(r"(?m)^\+\+\+ b/([^\r\n\t]+)", patch_path.read_text(encoding="utf-8"))
        patch_id = self.store.record_patch(
            self.analysis_id, artifact_id=applied or proposed, patch_type="test_patch", files=files,
            review_status="benchmark", application_status=application_status, attempt=result.attempt,
        )
        validation_id = self.validation_executions.get(result.attempt)
        if validation_id is not None:
            self.store.record_validation(
                self.analysis_id, patch_id=patch_id, execution_id=validation_id,
                status=result.technical_status, full_suite_executed=True, error=result.error,
            )

    def finish(
        self, *, success: bool, summary: str, error: str | None = None,
        run_directory: Path | None = None,
    ) -> None:
        if run_directory is not None:
            self._artifact(run_directory / "result.json", "report", "application/json")
            self._artifact(run_directory / "environment.json", "report", "application/json")
            self._artifact(run_directory / "code.diff", "diff", "text/x-diff")
        self.store.update_analysis(
            self.analysis_id, status="completed" if success else "failed", summary=summary, error=error,
        )
