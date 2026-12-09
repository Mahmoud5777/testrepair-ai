"""Application workflows used by local CLI and HTTP entry points."""

from pathlib import Path

from .ai.configuration import ACTIVE_PROVIDER
from .analysis.diagnostic_service import DiagnosticService
from .persistence import AnalysisStore
from .pipeline.control import checkpoint, progress
from .pipeline.external_runner import ExternalTestRunner, execution_redactor
from .repair.service import RepairService


def diagnose_analysis(analysis_id: str, *, storage_dir: Path | None = None, **options) -> dict:
    with AnalysisStore(storage_dir, redact=execution_redactor()) as store:
        return DiagnosticService(store, active_provider=ACTIVE_PROVIDER).diagnose(analysis_id, **options)


def run_analysis(
    path: Path, *, diagnose: bool, diagnostic_options: dict | None = None,
    propose_patch: bool = False, storage_dir: Path | None = None, **execution_options,
) -> dict:
    progress("preparing")
    result = ExternalTestRunner().run(path, storage_dir=storage_dir, **execution_options)
    checkpoint()
    if diagnose:
        progress("diagnosing")
        analysis_id = result["analysis_id"]
        diagnosis = diagnose_analysis(analysis_id, storage_dir=storage_dir, **(diagnostic_options or {}))
        result["diagnostic_report"] = diagnosis
        actionable = [
            item for item in diagnosis["diagnostics"]
            if item.get("contract", {}).get("business_category") in {"bug_probable", "test_obsolete"}
        ]
        if propose_patch and len(actionable) == 1:
            progress("proposing")
            with AnalysisStore(storage_dir, redact=execution_redactor()) as store:
                result["proposal"] = RepairService(store).generate(analysis_id, diagnosis_id=actionable[0]["diagnostic_id"])
    return result
