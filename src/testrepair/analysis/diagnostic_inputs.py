"""Persist the project context observed by an external test execution."""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testrepair.persistence import AnalysisStore

from .git_analyzer import GitComparison
from .java_evidence import JavaInputs
from .pytest_evidence import PytestObservation
from .requirements import RequirementsCollection

INPUTS_FILENAME = "diagnostic-inputs.json"
_INPUT_LIMIT = 8 * 1024 * 1024
CommitID = Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]


class DiagnosticInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = 1
    language: Literal["python", "java"] = "python"
    workspace_mode: Literal["copy", "direct"]
    commit: CommitID | None
    working_tree_status: Literal["clean", "dirty", "not_applicable", "unknown"]
    test_selection: str | None
    default_excludes: bool
    exclude_patterns: list[str]
    interpreter: str | None
    python_version: str | None
    pytest_version: str | None
    requirements_globs: list[str]
    requirements: RequirementsCollection | None
    diff: GitComparison | None
    repository_subdirectory: str | None = None
    pytest_observations: Annotated[list[PytestObservation], Field(max_length=48)] | None = None
    snapshot_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    java: JavaInputs | None = None


@dataclass(frozen=True)
class SavedInputs:
    artifact_id: str
    data: DiagnosticInputs


def load_inputs(store: AnalysisStore, analysis: dict, execution: dict) -> SavedInputs | None:
    entries = [
        entry for entry in analysis["artifacts"]
        if entry["execution_id"] == execution["id"] and entry["filename"] == INPUTS_FILENAME
    ]
    if len(entries) != 1:
        return None
    artifact_id = entries[0]["id"]
    try:
        blob = store.read_artifact(analysis["id"], artifact_id, max_bytes=_INPUT_LIMIT)
        inputs = DiagnosticInputs.model_validate_json(blob)
    except (OSError, RuntimeError, ValidationError, ValueError):
        return None
    return SavedInputs(artifact_id, inputs)
