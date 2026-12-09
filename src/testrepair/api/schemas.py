"""HTTP contracts for local analysis and review."""

from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, model_validator

from testrepair.local_config import RuntimeSettings

Identifier = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
BoundedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
GitReference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Provider = Literal["groq", "gemini", "openrouter"]
ProviderOrder = Literal["groq", "gemini", "openrouter", "ollama"]
Category = Literal["bug_probable", "test_obsolete", "uncertain"]
AnalysisState = Literal["pending", "running", "completed", "failed", "cancelled"]
ExecutionState = Literal["passed", "failed", "environment_error", "timeout", "cancelled"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="allow")


class DetectInput(Input):
    path: BoundedText
    build_tool: Literal["maven", "gradle"] | None = None
    base: GitReference | None = None
    head: GitReference | None = None


class AnalysisInput(DetectInput):
    trust_project: Literal[True]
    test_path: BoundedText | None = None
    java_test: BoundedText | None = None
    java_module: BoundedText | None = None
    requirements_file: BoundedText | None = None
    base_analysis_id: Identifier | None = None
    timeout: float | None = Field(None, gt=0, le=7200)
    backend: Literal["deterministic", "ai"] = "deterministic"
    keep_workspace: bool | None = None
    integration_tests: bool = False
    propose_patch: bool = True


class ReviewInput(Input):
    patch_id: int = Field(gt=0, strict=True)
    confirm: Literal[True]
    note: str | None = Field(None, max_length=500)


class PatchInput(Input):
    patch_id: int = Field(gt=0, strict=True)


class ValidateInput(PatchInput):
    trust_project: Literal[True]
    timeout: float | None = Field(None, gt=0, le=7200)


class GenerateInput(Input):
    diagnosis_id: Identifier | None = None


class ProviderInput(Input):
    name: Provider
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] | None = None
    key: SecretStr | None = Field(None, max_length=4096)
    clear_key: bool = False
    free_tier_confirmed: bool | None = None

    @model_validator(mode="after")
    def validate_change(self):
        if self.clear_key and self.key is not None:
            raise ValueError("Choose a new key or removal.")
        return self


class SettingsInput(Input):
    order: list[ProviderOrder] | None = Field(None, max_length=4)
    providers: list[ProviderInput] = Field(default_factory=list, max_length=3)
    runtime: RuntimeSettings | None = None

    @model_validator(mode="after")
    def distinct_providers(self):
        names = [item.name for item in self.providers]
        if len(names) != len(set(names)) or self.order is not None and len(self.order) != len(set(self.order)):
            raise ValueError("Use each provider at most once.")
        return self


class ProbeInput(Input):
    provider: Provider
    confirm: Literal[True]


class Project(BaseModel):
    id: int
    name: str
    local_path: str
    language: str | None
    framework: str | None
    build_tool: str | None
    first_detected_at: datetime
    last_analyzed_at: datetime
    last_analysis_id: str | None = None
    last_commit: str | None = None


class DetectedProject(Snapshot):
    path: str
    name: str
    language: str | None
    test_framework: str | None


class Detection(BaseModel):
    project: DetectedProject
    git: dict[str, Any]


class Activity(BaseModel):
    task: Literal["analyze", "generate", "apply", "validate"]
    state: Literal["queued", "running", "cancelling", "completed", "failed", "cancelled", "interrupted"]
    stage: str
    updated_at: datetime
    error: str | None = None


class Status(BaseModel):
    id: str
    status: AnalysisState
    activity: Activity | None
    summary: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class HistoryRow(Status):
    project: Project
    origin: str
    base_ref: str | None
    head_ref: str | None
    execution_status: ExecutionState | None
    diagnosis_categories: list[str]
    diagnostic_status: str | None
    patch_status: dict[str, Any] | None
    validation_status: str | None


class TestCase(Snapshot):
    name: str
    classname: str | None
    status: Literal["passed", "failed", "skipped", "error"]
    duration_seconds: float | None
    error: str | None
    stack_trace: str | None


class Execution(Snapshot):
    id: int
    phase: str
    framework: str
    status: ExecutionState
    command: list[str]
    test_cases: list[TestCase]


class Diagnosis(Snapshot):
    diagnostic_id: str
    test_name: str | None
    contract: dict[str, Any] | None = None
    evidence: list[dict[str, Any]]


class DiagnosisReport(Snapshot):
    analysis_id: str
    execution: dict[str, Any]
    diagnostics: list[Diagnosis]


class Artifact(BaseModel):
    id: str
    filename: str
    kind: str
    execution_id: int | None
    size_bytes: int
    sha256: str


class Patch(Snapshot):
    id: int
    analysis_id: str
    review_status: str
    application_status: str
    files: list[str]
    details: dict[str, Any]
    diff: str | None = None


class PatchView(BaseModel):
    patch: Patch | None
    validations: list[dict[str, Any]]


class Analysis(Status):
    project: Project
    origin: str
    base_ref: str | None
    head_ref: str | None
    working_tree_status: str | None
    options: dict[str, Any]
    test_executions: list[Execution]
    failure_reports: list[DiagnosisReport]
    patches: list[Patch]
    validations: list[dict[str, Any]]
    artifacts: list[Artifact]
    llm_calls: list[dict[str, Any]]


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class ProviderUsage(BaseModel):
    provider: str
    calls: int
    errors: int


class Dashboard(BaseModel):
    total_analyses: int
    statuses: dict[str, int]
    diagnoses: dict[str, int]
    proposed_patches: int
    validated_patches: int
    repair_success_rate: float | None
    average_execution_seconds: float | None
    providers: list[ProviderUsage]
    recent_analyses: list[HistoryRow]
    recent_projects: list[Project]


class Report(Snapshot):
    analysis_id: str
    project: Project
    executions: list[Execution]
    warnings: list[str]
    limitations: list[str]


class ProviderStatus(BaseModel):
    name: Provider
    enabled: bool
    model: str | None
    state: str
    credential_configured: bool
    credential_source: Literal["environment", "local"] | None
    requires_free_tier_confirmation: bool
    free_tier_confirmed: bool | None


class Settings(BaseModel):
    order: list[str]
    providers: list[ProviderStatus]
    runtime: RuntimeSettings
    active_storage: str
    overrides: list[str]
    docker: dict[str, Any]


class ConnectionTest(BaseModel):
    provider: Provider
    status: str
    duration_seconds: float
    reason: str | None = None
