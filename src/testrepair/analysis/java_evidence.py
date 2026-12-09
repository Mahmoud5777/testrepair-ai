"""Bind saved JUnit failure frames to test assertions and Java declarations."""

import os
import re
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testrepair.persistence import CaseRecord
from testrepair.pipeline.workspace import is_link
from testrepair.redaction import SecretRedactor

from .java_project import JavaProject
from .java_source import JUNIT_ANNOTATIONS, JavaDocument, call_target, enclosed, equality_elements, line, literal_return, scalar, walk
from .pytest_evidence import ObservedCall, SourceExcerpt, _safe_excerpt
from .requirements import sensitive_text

_FILE_LIMIT = 128 * 1024
_SNAPSHOT_LIMIT = 24 * 1024 * 1024
_FRAME = re.compile(
    r"(?m)^\s*at (?:[\w.@$+-]+/(?:[\w.@$+-]*/)?)?([\w.$]+)\.([\w$]+)\(([\w$.-]+\.java):([1-9][0-9]*)\)"
)
_FAILURE = re.compile(r"expected:\s*<(.*?)>\s*but was:\s*<(.*?)>\s*$", re.S)
_TEST_METHODS = JUNIT_ANNOTATIONS & {"Test", "RepeatedTest", "ParameterizedTest"}


class JavaExcerpt(SourceExcerpt):
    extension = ".java"


class JavaCall(ObservedCall):
    test: JavaExcerpt
    source: JavaExcerpt


class JavaObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    classname: str
    name: str
    module: str
    report_kind: str
    task: str
    method: str
    signature: str
    annotations: list[str]
    test: JavaExcerpt
    assertion_api: str | None
    assertion: str | None
    call: JavaCall | None


class JavaInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    build_tool: Literal["maven", "gradle"] | None
    java_home: str | None
    java_version: str | None
    launcher: str | None
    integration_tests: bool
    module: str | None
    observations: list[JavaObservation] = Field(max_length=48, default_factory=list)


def _read(path: Path) -> bytes:
    if path.resolve(strict=True) != path or is_link(path.lstat()) or not path.is_file():
        raise ValueError("Java source path changed.")
    with path.open("rb") as stream:
        data = stream.read(_FILE_LIMIT + 1)
    if len(data) > _FILE_LIMIT or data.startswith(b"\xef\xbb\xbf"):
        raise ValueError("Java source exceeds the observation limit or has a UTF-8 BOM.")
    data.decode("utf-8")
    return data


def snapshot_java_sources(root: Path, project: JavaProject) -> dict[str, bytes]:
    sources = {}
    total_size = 0
    layouts = {*project.source_directories, *project.test_directories}
    layouts.update(f"{module + '/' if module else ''}src/integrationTest/java" for module in ["", *project.modules])
    for layout in sorted(layouts):
        base = root / layout
        if not base.is_dir() or base.resolve() != base:
            continue
        for directory, folders, files in os.walk(base):
            current = Path(directory)
            folders[:] = sorted(name for name in folders if not name.startswith(".")
                                and not is_link((current / name).lstat()))
            for name in sorted(files):
                if not name.endswith(".java"):
                    continue
                file = current / name
                try:
                    data = _read(file)
                except (OSError, ValueError, RuntimeError):
                    continue
                if len(sources) >= 1024 or total_size + len(data) > _SNAPSHOT_LIMIT:
                    return sources
                sources[file.relative_to(root).as_posix()] = data
                total_size += len(data)
    return sources


def _document(root: Path, sources: dict[str, bytes], owner: str, module: str, *, test: bool):
    suffix = "/" + owner.split("$", 1)[0].replace(".", "/") + ".java"
    candidates = [
        path for path in sources if path.endswith(suffix)
        and ("/src/main/java/" in "/" + path) != test
    ]
    if module != ".":
        local = [path for path in candidates if path.startswith(module + "/")]
        if local:
            candidates = local
    if len(candidates) != 1:
        return None
    path = candidates[0]
    data = sources[path]
    if _read(root / path) != data:
        return None
    return path, JavaDocument(data)


def _excerpt(path: str, data: bytes, row: int, role: Literal["test", "source"], redact: SecretRedactor):
    rows = data.decode("utf-8").splitlines()
    start = max(1, row - 2)
    item = JavaExcerpt(file=path, role=role, line=row, start_line=start,
                       lines=[value[:400] for value in rows[start-1:row+2]], sha256=sha256(data).hexdigest())
    return _safe_excerpt(item, redact)


def java_case_identity(case: dict | CaseRecord) -> tuple[str, str, str, str, str]:
    if isinstance(case, CaseRecord):
        classname, name, details = case.classname, case.name, case.details
    else:
        classname, name, details = case.get("classname"), case["name"], case.get("details", {})
    return classname or "", name, details.get("module", "."), details.get("report_kind", ""), details.get("task", "test")


def _values_match(message: str, expected, actual) -> bool:
    match = _FAILURE.search(message)
    if not match:
        return False
    render = lambda value: str(value).lower() if type(value) is bool else str(value)
    return (match[1], match[2]) == (render(expected), render(actual)) and type(expected) is type(actual) and expected != actual


def _observe(root: Path, sources: dict[str, bytes], case: CaseRecord, redact: SecretRedactor) -> JavaObservation | None:
    owner, name, module, report_kind, task = java_case_identity(case)
    frames = [(method, filename, int(row)) for cls, method, filename, row in _FRAME.findall(case.stack_trace or "")
              if cls == owner and (name == method or name.startswith((method + "(", method + "[")))]
    if not frames or not (found := _document(root, sources, owner, module, test=True)):
        return None
    path, test = found
    method, filename, row = frames[0]
    if Path(path).name != filename:
        return None
    members = [item for item in test.members() if item.owner == owner and item.name == method
               and item.kind == "method" and enclosed(item.node, row) and set(item.annotations) & _TEST_METHODS]
    if len(members) != 1 or (excerpt := _excerpt(path, test.data, row, "test", redact)) is None:
        return None
    member = members[0]
    assertions = [(node, api) for node in walk(member.node) if enclosed(node, row) and (api := test.assertion_api(node))]
    assertion, api = assertions[0] if len(assertions) == 1 else (None, None)
    observed = test.text(assertion)
    call = None
    if (assertion is not None and api == "junit5" and case.status == "failed"
            and case.exception_type == "org.opentest4j.AssertionFailedError"):
        try:
            call = _bound_equality(root, sources, test, assertion, excerpt, module, case.error or "", redact)
        except (OSError, ValueError, RuntimeError):
            pass
    return JavaObservation(
        classname=owner, name=name, module=module, report_kind=report_kind, task=task, method=method,
        signature=redact.text(member.signature), annotations=list(member.annotations), test=excerpt,
        assertion_api=api, assertion=redact.text(observed[:800]) if observed else None, call=call,
    )


def _bound_equality(root, sources, test, assertion, excerpt, module, message, redact) -> JavaCall | None:
    elements = equality_elements(test, assertion)
    if not elements or not (binding := call_target(test, elements[1])):
        return None
    owner, method, static = binding
    if not (found := _document(root, sources, owner, module, test=False)):
        return None
    path, document = found
    candidates = [item for item in document.members() if item.owner == owner and item.name == method and item.kind == "method"]
    if len(candidates) != 1 or (returned := literal_return(candidates[0])) is None:
        return None
    modifiers = next((node for node in candidates[0].node.named_children if node.type == "modifiers"), None)
    if static != (modifiers is not None and any(node.type == "static" for node in modifiers.children)):
        return None
    expected, actual = scalar(test.text(elements[0])), scalar(document.text(returned))
    if not _values_match(message, expected, actual):
        return None
    symbol = f"{owner}.{method}"
    source = _excerpt(path, document.data, line(returned), "source", redact)
    if source is None or any("[REDACTED]" in value for value in (*source.lines, *excerpt.lines)) or any(
        isinstance(value, str) and sensitive_text(value, redact) for value in (expected, actual, symbol)
    ):
        return None
    return JavaCall(symbol=symbol, args=[], kwargs={}, expected=expected, actual=actual, test=excerpt, source=source)


def observe_java(root: Path, sources: dict[str, bytes], cases: list[CaseRecord], redact: SecretRedactor) -> list[JavaObservation]:
    results = []
    for case in [case for case in cases if case.status in {"failed", "error"}][:48]:
        try:
            if observation := _observe(root, sources, case, redact):
                results.append(observation)
        except (ImportError, OSError, ValueError, RuntimeError, ValidationError):
            continue
    return results
