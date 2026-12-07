"""Typed, validated data contracts for TestRepair AI.

These classes intentionally remain independent from the execution pipeline so
Member A can consume them without depending on the AI provider implementation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal


Diagnosis = Literal["test_obsolete", "bug_probable", "incertain"]
PromptVariant = Literal["P1", "P2"]


@dataclass(frozen=True)
class ContextFile:
    path: str
    content: str

    def __post_init__(self) -> None:
        if not self.path.strip():
            raise ValueError("ContextFile.path must not be empty")
        if not isinstance(self.content, str):
            raise TypeError("ContextFile.content must be a string")

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class FailureInfo:
    nodeid: str
    phase: str
    message: str
    traceback: str = ""

    def __post_init__(self) -> None:
        if not self.nodeid.strip():
            raise ValueError("FailureInfo.nodeid must not be empty")
        if self.phase not in {"setup", "call", "teardown", "collection", "unknown"}:
            raise ValueError(f"Unsupported failure phase: {self.phase}")

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class RepairContext:
    schema_version: str
    run_id: str
    scenario_id: str
    requirements: str
    source_files: tuple[ContextFile, ...] = field(default_factory=tuple)
    test_files: tuple[ContextFile, ...] = field(default_factory=tuple)
    failures: tuple[FailureInfo, ...] = field(default_factory=tuple)
    code_diff: str = ""
    attempt: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != "1.0":
            raise ValueError("schema_version must be '1.0'")
        if not self.run_id.strip():
            raise ValueError("run_id must not be empty")
        if not self.scenario_id.strip():
            raise ValueError("scenario_id must not be empty")
        if self.attempt not in (1, 2):
            raise ValueError("attempt must be 1 or 2")
        if not isinstance(self.requirements, str):
            raise TypeError("requirements must be a string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "scenario_id": self.scenario_id,
            "requirements": self.requirements,
            "source_files": [item.to_dict() for item in self.source_files],
            "test_files": [item.to_dict() for item in self.test_files],
            "failures": [item.to_dict() for item in self.failures],
            "code_diff": self.code_diff,
            "attempt": self.attempt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RepairContext":
        allowed = {
            "schema_version", "run_id", "scenario_id", "requirements",
            "source_files", "test_files", "failures", "code_diff", "attempt",
        }
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(f"Unknown RepairContext fields: {sorted(unknown)}")
        return cls(
            schema_version=data.get("schema_version", "1.0"),
            run_id=data["run_id"],
            scenario_id=data["scenario_id"],
            requirements=data.get("requirements", ""),
            source_files=tuple(ContextFile(**item) for item in data.get("source_files", [])),
            test_files=tuple(ContextFile(**item) for item in data.get("test_files", [])),
            failures=tuple(FailureInfo(**item) for item in data.get("failures", [])),
            code_diff=data.get("code_diff", ""),
            attempt=data.get("attempt", 1),
        )


@dataclass(frozen=True)
class RepairProposal:
    schema_version: str
    scenario_id: str
    diagnosis: Diagnosis
    justification: str
    missing_information: tuple[str, ...] = field(default_factory=tuple)
    patch: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != "1.0":
            raise ValueError("schema_version must be '1.0'")
        if not self.scenario_id.strip():
            raise ValueError("scenario_id must not be empty")
        if self.diagnosis not in {"test_obsolete", "bug_probable", "incertain"}:
            raise ValueError("Unsupported diagnosis")
        if self.diagnosis in {"bug_probable", "incertain"} and self.patch is not None:
            raise ValueError("patch must be null unless diagnosis is test_obsolete")
        if self.diagnosis == "test_obsolete" and (
            not isinstance(self.patch, str) or not self.patch.strip()
        ):
            raise ValueError("test_obsolete requires a non-empty patch")
        if not isinstance(self.justification, str) or not self.justification.strip():
            raise ValueError("justification must not be empty")
        if not isinstance(self.missing_information, (list, tuple)) or any(
            not isinstance(item, str) or not item.strip() for item in self.missing_information
        ):
            raise ValueError("missing_information must contain non-empty strings")
        if self.diagnosis == "incertain" and not self.missing_information:
            raise ValueError("incertain requires missing_information")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scenario_id": self.scenario_id,
            "diagnosis": self.diagnosis,
            "justification": self.justification,
            "missing_information": list(self.missing_information),
            "patch": self.patch,
        }


@dataclass(frozen=True)
class ModelSettings:
    prompt_variant: PromptVariant = "P1"
    timeout_seconds: int = 60
    log_dir: str = "results/prompt_logs"
    temperature: float = 0.0

    def __post_init__(self) -> None:
        if self.prompt_variant not in {"P1", "P2"}:
            raise ValueError("prompt_variant must be P1 or P2")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not self.log_dir.strip():
            raise ValueError("log_dir must not be empty")
        if not 0.0 <= self.temperature <= 2.0:
            raise ValueError("temperature must be between 0 and 2")


@dataclass(frozen=True)
class AnalysisRecord:
    proposal: RepairProposal | None
    technical_status: str
    run_id: str
    model_id: str = "unknown"
    duration_seconds: float = 0.0
    token_usage: dict[str, int] | None = None
    cost: float | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id must not be empty")
        if self.duration_seconds < 0:
            raise ValueError("duration_seconds cannot be negative")
        if self.cost is not None and self.cost < 0:
            raise ValueError("cost cannot be negative")
