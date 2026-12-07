"""Version 1.0 data exchanged between the pipeline and the AI backend."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol

SCHEMA_VERSION = "1.0"
Diagnosis = Literal["test_obsolete", "bug_probable", "incertain"]
TechnicalStatus = Literal[
    "no_failure", "invalid_response", "provider_error", "no_patch",
    "patch_rejected", "tests_passed", "tests_failed", "timeout", "technical_error",
]


@dataclass(frozen=True)
class FileContent:
    path: str
    content: str


@dataclass(frozen=True)
class TestFailure:
    nodeid: str
    phase: Literal["collection", "test"]
    message: str
    traceback: str


@dataclass(frozen=True)
class RepairContext:
    schema_version: str
    run_id: str
    scenario_id: str
    requirements: str
    source_files: tuple[FileContent, ...]
    test_files: tuple[FileContent, ...]
    failures: tuple[TestFailure, ...]
    code_diff: str
    attempt: int


@dataclass(frozen=True)
class RepairProposal:
    schema_version: str
    scenario_id: str
    diagnosis: Diagnosis
    justification: str
    missing_information: tuple[str, ...]
    patch: str | None


@dataclass(frozen=True)
class ModelSettings:
    prompt_variant: Literal["P1", "P2"]
    model_id: str
    timeout_seconds: float = 60.0
    temperature: float = 0.0


@dataclass(frozen=True)
class AnalysisRecord:
    proposal: RepairProposal | None = None
    error: str | None = None
    error_kind: Literal["provider_error", "invalid_response", "timeout"] | None = None
    prompt: str | None = None
    raw_response: str | None = None
    duration_seconds: float | None = None
    token_usage: dict[str, int] | None = None
    cost: float | None = None
    retryable: bool | None = None
    provider_metadata: dict[str, Any] | None = None


class Analyzer(Protocol):
    def __call__(self, context: RepairContext, settings: ModelSettings) -> AnalysisRecord:
        ...


@dataclass(frozen=True)
class PytestSummary:
    exit_code: int | None
    passed: int
    failed: int
    errors: int
    skipped: int


@dataclass(frozen=True)
class RunResult:
    schema_version: str
    run_id: str
    scenario_id: str
    prompt_variant: str
    model_id: str
    attempt: int
    diagnosis: Diagnosis | None
    technical_status: TechnicalStatus
    stage: str
    before_summary: PytestSummary | None
    after_summary: PytestSummary | None
    patch_path: str | None
    log_path: str
    duration_seconds: float
    token_usage: dict[str, int] | None
    cost: float | None
    error: str | None
    applied_patch_path: str | None = None
