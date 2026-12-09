"""Versioned Python diagnostic records bound to locally verified evidence."""

from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationInfo, model_validator

BusinessCategory = Literal["test_obsolete", "bug_probable", "uncertain"]
TechnicalStatus = Literal["passed", "failed", "environment_error", "timeout", "cancelled"]
Confidence = Literal["low", "medium", "high"]
Identifier = Annotated[str, Field(min_length=1)]
RowID = Annotated[int, Field(gt=0)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ExaminedState(_StrictModel):
    analysis_id: Identifier
    execution_id: RowID
    phase: Literal["base", "head", "validation"]
    commit: str | None
    working_tree_status: str | None
    workspace_mode: Literal["copy", "direct"] | None
    test_result_id: RowID | None


class DiagnosticHypothesis(_StrictModel):
    id: Identifier
    summary: str | None
    confidence: Confidence
    evidence_ids: list[Identifier]


class ProviderMetadata(_StrictModel):
    provider: Identifier
    model: Identifier
    requested_model: Identifier | None = None
    served_model: Identifier | None = None


@dataclass(frozen=True)
class DiagnosticVerification:
    state: ExaminedState
    technical_status: TechnicalStatus
    evidence_ids: frozenset[str]
    requirement_ids: frozenset[str] = frozenset()


class DiagnosticContractV1(_StrictModel):
    """Read or create a V1 record with its trusted state and evidence catalog."""

    contract_version: Literal["1.0"]
    business_category: BusinessCategory | None
    technical_status: TechnicalStatus
    summary: Identifier
    explanation: str | None
    evidence_ids: list[Identifier]
    hypotheses: list[DiagnosticHypothesis]
    confidence: Confidence
    missing_information: list[Identifier]
    limitations: list[Identifier]
    examined_state: ExaminedState
    provider: ProviderMetadata | None
    prompt_version: Identifier | None
    created_at: AwareDatetime
    expected_behavior: str | None = None
    observed_behavior: str | None = None
    requirement_ids: list[Identifier] = Field(default_factory=list)
    confidence_justification: Identifier | None = None

    @model_validator(mode="after")
    def verify(self, info: ValidationInfo) -> Self:
        verified = info.context
        if not isinstance(verified, DiagnosticVerification):
            raise ValueError("Validated execution state and evidence IDs are required.")
        if self.examined_state != verified.state or self.technical_status != verified.technical_status:
            raise ValueError("The diagnostic state does not match the recorded execution.")
        references = set(self.evidence_ids)
        for hypothesis in self.hypotheses:
            references.update(hypothesis.evidence_ids)
        if not references <= verified.evidence_ids:
            raise ValueError("The diagnosis refers to evidence outside the recorded catalog.")
        if not set(self.requirement_ids) <= verified.requirement_ids:
            raise ValueError("The diagnosis refers to requirements outside the recorded catalog.")
        if self.technical_status in {"environment_error", "timeout", "cancelled"}:
            if self.business_category is not None:
                raise ValueError("Interrupted or invalid executions cannot have a business diagnosis.")
        elif self.business_category is None:
            raise ValueError("A business category is required for the recorded execution.")
        if self.business_category in {"test_obsolete", "bug_probable"} and not self.evidence_ids:
            raise ValueError("A business conclusion requires supporting evidence.")
        return self
