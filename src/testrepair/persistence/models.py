"""Relational schema for the analysis history."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ANALYSIS_STATES = ("pending", "running", "completed", "failed", "cancelled")
ANALYSIS_ORIGINS = ("external", "benchmark")
EXECUTION_PHASES = ("base", "head", "validation")
EXECUTION_STATES = ("passed", "failed", "environment_error", "timeout", "cancelled")
CASE_STATES = ("passed", "failed", "skipped", "error")
DIAGNOSES = ("test_obsolete", "bug_probable", "uncertain")
PATCH_TYPES = ("test_patch", "source_patch")


class Base(DeclarativeBase):
    pass


def choices(field: str, values: tuple[str, ...]) -> CheckConstraint:
    return CheckConstraint(f"{field} IN {values!r}", name=f"valid_{field}")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    local_path: Mapped[str]
    path_key: Mapped[str] = mapped_column(unique=True)
    language: Mapped[str | None]
    framework: Mapped[str | None]
    build_tool: Mapped[str | None]
    first_detected_at: Mapped[datetime]
    last_analyzed_at: Mapped[datetime]


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (
        choices("origin", ANALYSIS_ORIGINS),
        choices("status", ANALYSIS_STATES),
        Index("ix_analyses_created_at_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    origin: Mapped[str]
    status: Mapped[str]
    base_ref: Mapped[str | None]
    head_ref: Mapped[str | None]
    working_tree_status: Mapped[str | None]
    options: Mapped[dict[str, Any]] = mapped_column(JSON)
    activity: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    summary: Mapped[str | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class TestExecution(Base):
    __tablename__ = "test_executions"
    __table_args__ = (
        choices("phase", EXECUTION_PHASES),
        choices("status", EXECUTION_STATES),
        CheckConstraint("attempt >= 1", name="positive_attempt"),
        CheckConstraint("duration_seconds >= 0", name="valid_duration"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str]
    attempt: Mapped[int]
    framework: Mapped[str]
    command: Mapped[list[str]] = mapped_column(JSON)
    status: Mapped[str]
    exit_code: Mapped[int | None]
    duration_seconds: Mapped[float | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime]
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class TestCaseResult(Base):
    __tablename__ = "test_case_results"
    __table_args__ = (
        choices("status", CASE_STATES),
        CheckConstraint("duration_seconds >= 0", name="valid_duration"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[int] = mapped_column(
        ForeignKey("test_executions.id", ondelete="CASCADE"), index=True,
    )
    name: Mapped[str]
    classname: Mapped[str | None]
    status: Mapped[str]
    duration_seconds: Mapped[float | None]
    error: Mapped[str | None]
    exception_type: Mapped[str | None]
    stack_trace: Mapped[str | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Diagnosis(Base):
    __tablename__ = "diagnoses"
    __table_args__ = (
        choices("category", DIAGNOSES),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="valid_confidence"),
        CheckConstraint("attempt >= 1", name="positive_attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    category: Mapped[str]
    summary: Mapped[str]
    explanation: Mapped[str | None]
    confidence: Mapped[float | None]
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    missing_information: Mapped[list[str]] = mapped_column(JSON)
    method: Mapped[str]
    provider: Mapped[str | None]
    model: Mapped[str | None]
    attempt: Mapped[int]
    created_at: Mapped[datetime]


class FailureReport(Base):
    __tablename__ = "failure_reports"
    __table_args__ = (CheckConstraint("diagnostic_count >= 0", name="valid_diagnostic_count"),)

    execution_id: Mapped[int] = mapped_column(
        ForeignKey("test_executions.id", ondelete="CASCADE"), primary_key=True,
    )
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    diagnostic_count: Mapped[int]
    report: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime]


class LLMCall(Base):
    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint("attempt >= 1", name="positive_attempt"),
        CheckConstraint("duration_seconds >= 0", name="valid_duration"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="valid_tokens"),
        CheckConstraint("cost >= 0", name="valid_cost"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    task: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    attempt: Mapped[int]
    status: Mapped[str]
    duration_seconds: Mapped[float | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost: Mapped[float | None]
    error: Mapped[str | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime]


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (CheckConstraint("size_bytes >= 0", name="valid_size"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_executions.id", ondelete="SET NULL"), index=True,
    )
    kind: Mapped[str]
    filename: Mapped[str]
    relative_path: Mapped[str] = mapped_column(unique=True)
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[str]
    created_at: Mapped[datetime]


class Patch(Base):
    __tablename__ = "patches"
    __table_args__ = (
        choices("patch_type", PATCH_TYPES),
        CheckConstraint("attempt >= 1", name="positive_attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"), index=True)
    patch_type: Mapped[str]
    files: Mapped[list[str]] = mapped_column(JSON)
    review_status: Mapped[str]
    application_status: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    attempt: Mapped[int]
    created_at: Mapped[datetime]


class Validation(Base):
    __tablename__ = "validations"

    id: Mapped[int] = mapped_column(primary_key=True)
    patch_id: Mapped[int] = mapped_column(ForeignKey("patches.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_executions.id", ondelete="SET NULL"), index=True,
    )
    status: Mapped[str]
    targeted_tests: Mapped[list[str]] = mapped_column(JSON)
    full_suite_executed: Mapped[bool]
    regressions: Mapped[list[str]] = mapped_column(JSON)
    error: Mapped[str | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime]
