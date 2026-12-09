"""Validate and redact the observations emitted by the pytest worker."""

from pathlib import PurePosixPath
from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError, model_validator

from testrepair.redaction import SecretRedactor

from .requirements import sensitive_text

Scalar = Annotated[str, Field(max_length=160)] | bool | Annotated[int, Field(ge=-(2**63), lt=2**63)] | FiniteFloat | None
Line = Annotated[int, Field(gt=0)]


class SourceExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    extension: ClassVar[str] = ".py"

    file: str = Field(min_length=1, max_length=1024)
    role: Literal["test", "source"]
    line: Line
    start_line: Line
    lines: list[Annotated[str, Field(max_length=400)]] = Field(min_length=1, max_length=7)
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None

    @model_validator(mode="after")
    def verify_location(self) -> Self:
        path = PurePosixPath(self.file)
        if (
            path.is_absolute() or path.as_posix() != self.file or path.suffix != self.extension
            or any(part.startswith(".") or ":" in part or "\\" in part for part in path.parts)
            or not self.start_line <= self.line < self.start_line + len(self.lines)
        ):
            raise ValueError("Invalid captured source location.")
        return self


class ObservedCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    symbol: str = Field(min_length=3, max_length=256)
    args: list[Scalar] = Field(max_length=10)
    kwargs: dict[str, Scalar] = Field(max_length=10)
    expected: Scalar
    actual: Scalar
    test: SourceExcerpt
    source: SourceExcerpt

    @model_validator(mode="after")
    def verify_equality(self) -> Self:
        names = self.symbol.split(".")
        if (
            len(names) < 2 or not all(name.isidentifier() for name in (*names, *self.kwargs))
            or self.expected == self.actual or self.test.role != "test" or self.source.role != "source"
        ):
            raise ValueError("Invalid observation of a failed Python equality assertion.")
        return self


class PytestObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    node_id: str = Field(min_length=1, max_length=2048)
    name: str = Field(min_length=1, max_length=1024)
    classname: str = Field(max_length=1024)
    phase: Literal["setup", "call", "teardown"]
    excerpts: list[SourceExcerpt] = Field(max_length=5)
    call: ObservedCall | None


def _safe_excerpt(excerpt: SourceExcerpt, redact: SecretRedactor) -> SourceExcerpt | None:
    if sensitive_text(excerpt.file, redact):
        return None
    lines = excerpt.lines
    if any("PRIVATE KEY-----" in line for line in lines):
        lines = ["[REDACTED]"] * len(lines)
    else:
        lines = ["[REDACTED]" if sensitive_text(line, redact) else line for line in lines]
    return excerpt.model_copy(update={"lines": lines})


def read_observations(raw: object, redact: SecretRedactor) -> list[PytestObservation]:
    if not isinstance(raw, list):
        return []
    observations = []
    for record in raw[:48]:
        try:
            observation = PytestObservation.model_validate(record)
        except ValidationError:
            continue
        if any(sensitive_text(value, redact) for value in (observation.node_id, observation.name, observation.classname)):
            continue
        excerpts = [
            safe for item in observation.excerpts if (safe := _safe_excerpt(item, redact)) is not None
        ]
        call = observation.call
        if call is not None:
            values = (call.symbol, *call.args, *call.kwargs, *call.kwargs.values(), call.expected, call.actual)
            test, source = _safe_excerpt(call.test, redact), _safe_excerpt(call.source, redact)
            if (
                test is None or source is None or test.lines != call.test.lines or source.lines != call.source.lines
                or any(isinstance(value, str) and sensitive_text(value, redact) for value in values)
            ):
                call = None
            else:
                call = call.model_copy(update={"test": test, "source": source})
        observations.append(observation.model_copy(update={"excerpts": excerpts, "call": call}))
    return observations
