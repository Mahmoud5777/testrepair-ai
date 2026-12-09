"""Read individual results from JUnit XML reports."""

import math
import re
from xml.etree import ElementTree

from .store import CaseRecord


def parse_junit(text: str) -> ElementTree.Element:
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, flags=re.IGNORECASE):
        raise ValueError("XML declarations are not supported.")
    return ElementTree.fromstring(text)


def junit_cases(root: ElementTree.Element) -> list[CaseRecord]:
    if root.tag not in {"testsuite", "testsuites"}:
        raise ValueError("Unexpected JUnit document.")
    return [junit_case(item) for item in root.iter("testcase")]


def junit_case(item: ElementTree.Element) -> CaseRecord:
    status = "passed"
    problem = None
    for tag in ("error", "failure", "skipped"):
        problem = item.find(tag)
        if problem is not None:
            status = "failed" if tag == "failure" else tag
            break
    time = item.get("time")
    duration = float(time) if time is not None else None
    if duration is not None and (not math.isfinite(duration) or duration < 0):
        raise ValueError("Invalid JUnit test duration.")
    return CaseRecord(
        name=item.attrib["name"], classname=item.get("classname"), status=status,
        duration_seconds=duration, error=problem.get("message") if problem is not None else None,
        exception_type=problem.get("type") if problem is not None else None,
        stack_trace=problem.text if problem is not None and status != "skipped" else None,
    )
