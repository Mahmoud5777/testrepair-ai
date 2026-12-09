"""Normalize fresh Surefire, Failsafe, and Gradle reports with per-file provenance."""

import math
import re
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as XML

from testrepair.persistence import CaseRecord
from testrepair.persistence.junit import junit_case, parse_junit
from testrepair.redaction import SecretRedactor

from .external_junit import JavaTestRequest, report_signatures
from .external_process import ChildResult

_REPORT_LIMIT = 16 * 1024 * 1024
_CASE_LIMIT = 50_000
_ERRORS = {
    "compilation_error": re.compile(
        r"compilation (?:failure|failed)|:compile\w*Java\s+FAILED|invalid (?:source|target) release|error: release version", re.I,
    ),
    "dependency_resolution": re.compile(
        r"could not (?:resolve|find|download)|non-resolvable parent|failed to collect dependencies"
        r"|has not been downloaded|no cached version|cannot access .* in offline mode|missing dependency", re.I,
    ),
    "test_discovery_error": re.compile(r"no tests (?:found for given includes|matching pattern)|failed to discover tests", re.I),
    "build_configuration_error": re.compile(
        r"non-parseable pom|malformed pom|the build could not read|a problem occurred (?:configuring|evaluating)"
        r"|task .* not found|could not compile (?:build|settings) file|project .* not found in root project", re.I,
    ),
}
_NO_TESTS = re.compile(r"\bNo tests to run\b|:test\s+NO-SOURCE|Tests run: 0\b", re.I)
_ASSERTION_TYPE = re.compile(r"(?:^|\.)(?:AssertionError|AssertionFailedError|MultipleFailuresError|ComparisonFailure)$")


@dataclass(frozen=True)
class JavaReports:
    cases: list[CaseRecord]
    paths: list[str]
    issues: list[dict[str, str]]
    xml: str | None


def _origin(path: Path, tool: str, modules: list[str]) -> dict:
    parts = path.parts
    if tool == "maven":
        kind = "failsafe" if "failsafe-reports" in parts else "surefire" if "surefire-reports" in parts else "maven_junit"
        task = "verify" if kind == "failsafe" else "test"
    else:
        kind = "gradle"
        task = parts[parts.index("test-results") + 1] if "test-results" in parts[:-2] else "test"
    relative = path.as_posix()
    module = max((module for module in modules if relative.startswith(module + "/")), key=len, default=".")
    return {"report_path": relative, "report_kind": kind, "module": module, "task": task}


def _clean_xml(root: XML.Element, redact: SecretRedactor) -> None:
    for element in root.iter():
        for attribute in tuple(element.attrib):
            element.attrib[attribute] = redact.text(element.attrib[attribute])
        element.text = redact.optional(element.text)


def collect_java_reports(
    workspace: Path, before: dict[Path, tuple[int, int, int]], tool: str, modules: list[str], redact: SecretRedactor,
) -> JavaReports:
    cases, paths, issues = [], [], []
    seen = set()
    size = 0
    combined = XML.Element("testsuites")
    try:
        signatures = report_signatures(workspace)
    except (OSError, ValueError, RuntimeError):
        return JavaReports([], [], [{"path": ".", "status": "invalid", "message": "Report directories could not be read."}], None)
    for path, signature in sorted(signatures.items()):
        if before.get(path) == signature:
            continue
        relative = path.relative_to(workspace)
        origin = _origin(relative, tool, modules)
        paths.append(relative.as_posix())

        def issue(status: str, message: str) -> None:
            issues.append({"path": relative.as_posix(), "status": status, "message": message})

        try:
            size += signature[-1]
            if size > _REPORT_LIMIT or len(cases) >= _CASE_LIMIT:
                issue("invalid", "The combined JUnit report limit was reached.")
                break
            if path.resolve(strict=True) != path:
                raise ValueError("Report path changed.")
            with path.open("rb") as stream:
                raw = stream.read(signature[-1] + 1)
            if len(raw) != signature[-1]:
                raise ValueError("Report size changed.")
            identity = (origin["module"], origin["task"], sha256(raw).digest())
            if identity in seen:
                issue("duplicate", "An identical report for this module and task was already read.")
                continue
            report = parse_junit(raw.decode("utf-8-sig"))
            if report.tag not in {"testsuite", "testsuites"} or not list(report.iter("testsuite")):
                raise ValueError("Expected a JUnit suite.")
        except (OSError, ValueError, XML.ParseError, RuntimeError):
            issue("invalid", "The JUnit report is malformed, empty, or unreadable.")
            continue
        seen.add(identity)
        for suite in report.iter("testsuite"):
            target = XML.SubElement(combined, "testsuite", {
                **redact.value(origin), **({"name": redact.text(suite.get("name"))} if suite.get("name") else {}),
            })
            for element in suite.findall("testcase"):
                if len(cases) >= _CASE_LIMIT:
                    issue("invalid", "The test case limit was reached.")
                    break
                name = element.get("name") or element.get("methodname")
                if not name:
                    issue("invalid", "A test case is missing its name.")
                    continue
                fields = {"name": name}
                if classname := element.get("classname"):
                    fields["classname"] = classname
                if duration := element.get("time"):
                    try:
                        seconds = float(duration)
                        if not math.isfinite(seconds) or seconds < 0:
                            raise ValueError()
                        fields["time"] = duration
                    except ValueError:
                        issue("metadata", "An invalid optional test duration was omitted.")
                normalized = XML.SubElement(target, "testcase", fields)
                for tag in ("error", "failure", "skipped"):
                    if (problem := element.find(tag)) is not None:
                        kind = problem.get("type")
                        if tag == "failure" and kind and not (
                            _ASSERTION_TYPE.search(kind) or kind.startswith("org.mockito.exceptions.verification.")
                        ):
                            tag = "error"
                        normalized.append(XML.Element(tag, {
                            key: value for key, value in problem.attrib.items() if key in {"message", "type"}
                        }))
                        normalized[-1].text = problem.text
                        break
                _clean_xml(normalized, redact)
                parsed = junit_case(normalized)
                skipped = normalized.find("skipped")
                details = {
                    **origin, "suite": suite.get("name"), "method": element.get("methodname"),
                    "skipped_reason": (skipped.get("message") or skipped.text) if skipped is not None else None,
                }
                cases.append(replace(parsed, details=redact.value(details)))
    return JavaReports(cases, redact.value(paths), redact.value(issues),
                       XML.tostring(combined, encoding="unicode") if len(combined) else None)


def classify_build(process: ChildResult, reports: JavaReports, request: JavaTestRequest) -> tuple[str, str | None, str | None]:
    if process.stop_reason:
        status = "environment_error" if process.stop_reason == "launch_error" else process.stop_reason
        return status, process.stop_reason, f"Java build stopped ({process.stop_reason})."
    output = process.stdout + "\n" + process.stderr
    if process.returncode != 0:
        for issue, pattern in _ERRORS.items():
            if pattern.search(output):
                return "environment_error", issue, "The Java build could not complete. Read the saved build output."
    if any(item["status"] == "invalid" for item in reports.issues):
        return "report_error", "invalid_junit_xml", "One or more JUnit reports are incomplete or invalid."
    if reports.cases:
        failures = {case.status for case in reports.cases} & {"failed", "error"}
        if failures:
            issue = "junit_test_error" if "error" in failures else "junit_assertion_failure"
            return "tests_failed", issue, "JUnit reported failed or errored tests."
    if process.returncode != 0:
        return "environment_error", "java_build_error", "The Java build failed. Read the saved build output."
    if request.compile_only:
        return "tests_passed", None, None
    if not reports.cases:
        if reports.paths or _NO_TESTS.search(output):
            return "no_tests", "no_tests", "The build reported no JUnit test cases."
        return "report_error", "missing_junit_xml", "The build produced no fresh JUnit XML reports."
    return "tests_passed", None, None
