"""Load and classify individual failures without running the project."""

import json
import re
from dataclasses import asdict, dataclass
from xml.etree import ElementTree

from testrepair.persistence import AnalysisStore
from testrepair.persistence.junit import junit_cases, parse_junit

_EXCEPTIONS = (
    "AssertionError", "TypeError", "AttributeError", "ImportError", "ModuleNotFoundError",
    "NameError", "ValueError", "KeyError", "IndexError", "SyntaxError", "IndentationError",
    "RuntimeError", "OSError", "FileNotFoundError", "PermissionError", "TimeoutError",
    "FixtureLookupError", "NotImplementedError", "ZeroDivisionError",
)
_EXCEPTION = re.compile(
    r"(?m)^\s*(?:E\s+|[\w.:]+\s*)?(" + "|".join(_EXCEPTIONS) + r")(?=[:\s]|$)"
)
_TERMINAL_EXCEPTION = re.compile(r":\d+:\s*(" + "|".join(_EXCEPTIONS) + r")(?=[:\s]|$)")
_ASSERTION = re.compile(r"(?m)^\s*(?:E\s+)?assert\s+")
_EXPECTED_EXCEPTION = re.compile(r"(?m)^[ \t]*(?:E[ \t]+)?Failed:[ \t]+DID NOT RAISE\b")
_CUSTOM_EXCEPTION = re.compile(
    r"(?m)^[ \t]*(?:E[ \t]+)?(?:[A-Za-z_]\w*\.)+[A-Z]\w{0,90}(?:Error|Exception|Exceeded):"
)
_FRAME = re.compile(
    r"""(?m)^\s*(?:File ["'](?P<quoted>[^"'\r\n]+\.py)["'], line (?P<qline>\d+)"""
    r"""|(?P<short>(?:[A-Za-z]:)?[^:\r\n]+\.py):(?P<sline>\d+)(?=[:\s]|$))"""
)
_RUN_ISSUES = {
    "pytest_missing": "DEPENDENCY_ERROR", "missing_dependency": "DEPENDENCY_ERROR",
    "import_error": "ImportError", "invalid_interpreter": "ENVIRONMENT_ERROR", "environment_error": "ENVIRONMENT_ERROR",
    "missing_interpreter": "ENVIRONMENT_ERROR", "launch_error": "ENVIRONMENT_ERROR",
    "unsupported_project": "CONFIGURATION_ERROR", "pytest_error": "CONFIGURATION_ERROR",
    "incompatible_python": "PYTHON_COMPATIBILITY", "no_tests": "CONFIGURATION_ERROR",
    "collection_error": "COLLECTION_ERROR", "timeout": "TIMEOUT", "cancelled": "INTERRUPTED",
    "missing_junit_xml": "REPORT_ERROR", "invalid_junit_xml": "REPORT_ERROR",
    "invalid_collection_report": "REPORT_ERROR",
}
_ARTIFACT_LIMITS = {
    "junit.xml": 16 * 1024 * 1024, "collection.junit.xml": 16 * 1024 * 1024,
    "pytest.json": 4 * 1024 * 1024, "stdout.txt": 1024 * 1024, "stderr.txt": 1024 * 1024,
}


@dataclass(frozen=True)
class Frame:
    path: str
    line: int


@dataclass(frozen=True)
class Evidence:
    kind: str
    detail: str
    file: str | None = None
    line: int | None = None
    artifact_id: str | None = None


@dataclass(frozen=True)
class Failure:
    test_name: str | None
    classname: str | None
    file_hint: str | None
    error_type: str
    error_message: str | None
    phase: str
    categories: tuple[str, ...]
    frames: tuple[Frame, ...]
    evidence: tuple[Evidence, ...]
    result_id: int | None = None
    stack_trace: str | None = None


def _frames(trace: str) -> tuple[Frame, ...]:
    frames = []
    for match in _FRAME.finditer(trace):
        path = (match["quoted"] or match["short"]).strip()
        number = match["qline"] or match["sline"]
        if path and len(number) <= 8:
            frames.append(Frame(path, int(number)))
    return tuple(frames[-30:])


def _exception(recorded: str | None, message: str, trace: str) -> str | None:
    name = (recorded or "").rsplit(".", 1)[-1]
    if name in _EXCEPTIONS:
        return name
    for text in (message, trace):
        if _EXPECTED_EXCEPTION.search(text):
            return "EXPECTED_EXCEPTION_NOT_RAISED"
        found = [*_EXCEPTION.findall(text), *_TERMINAL_EXCEPTION.findall(text)]
        if found:
            return found[-1]
        if _CUSTOM_EXCEPTION.search(text):
            return "CUSTOM_EXCEPTION"
    return "AssertionError" if _ASSERTION.search(message) or _ASSERTION.search(trace) else None


def _failure(
    case: dict, source: tuple[str, str] | None, previous: dict | None, run: dict,
    logs: dict[str, tuple[str, str]], runtime: dict, *, single: bool,
) -> Failure:
    message = str(case.get("error") or (previous or {}).get("message") or "")[:4096]
    trace = str(case.get("stack_trace") or (previous or {}).get("traceback") or "")[-65536:]
    issue = run.get("error_kind")
    phase = "collection" if (
        (previous or {}).get("phase") == "collection"
        or (run.get("collection_exit_code") not in {None, 0} and run.get("execution") is None)
        or message == "collection failure"
    ) else "test" if case.get("name") else "execution"
    categories = []
    if phase == "collection":
        categories.append("COLLECTION_ERROR")
    fixture = (re.search(r"\bfailed on (?:setup|teardown)\b|\bfixture\b[^\n]*\bnot found\b", message, re.I)
               or case.get("exception_type") == "FixtureLookupError")
    if fixture:
        categories.append("FIXTURE_ERROR")
        phase = "fixture"
    if re.search(r"unittest[/\\]mock\.py|expected .* to (?:have been|be) called", message + "\n" + trace, re.I):
        categories.append("MOCK_ERROR")
    captured = _exception(case.get("exception_type"), message, trace)
    framework = run.get("framework") or "pytest"
    if framework == "junit" and (case.get("exception_type") or "").rsplit(".", 1)[-1] in {
        "AssertionFailedError", "MultipleFailuresError",
    }:
        captured = "AssertionError"
    facts = [Evidence(f"{framework}_result", f"Échec ou erreur consigné dans l’exécution {framework}.")]
    if source:
        facts.append(Evidence(source[0], "Résultat du test corroboré par un artefact de cette exécution.", artifact_id=source[1]))
    if single:
        for log, (text, artifact_id) in logs.items():
            logged = _exception(None, "", text)
            if logged and captured in {None, logged}:
                captured = logged
                facts.append(Evidence(log, "Type d’exception présent dans la sortie enregistrée.", artifact_id=artifact_id))
    if runtime:
        facts.append(Evidence("runtime_environment", "Versions de l’environnement disponibles dans les données d’exécution."))
    mapped = _RUN_ISSUES.get(issue)
    if mapped:
        categories.append(mapped)
        facts.append(Evidence("execution_status", "Statut technique consigné par le runner."))
    if captured == "ModuleNotFoundError":
        categories.append("DEPENDENCY_ERROR")
    if captured == "FixtureLookupError" and "FIXTURE_ERROR" not in categories:
        categories.append("FIXTURE_ERROR")
    if captured:
        if captured == "EXPECTED_EXCEPTION_NOT_RAISED":
            facts.append(Evidence("expected_exception", "pytest indique que l’exception attendue n’a pas été levée."))
        else:
            facts.append(Evidence("exception", f"Type d’erreur classé à partir de la trace : {captured}."))
    label = captured or mapped or next((tag for tag in ("FIXTURE_ERROR", "MOCK_ERROR", "COLLECTION_ERROR")
                                        if tag in categories), "UNKNOWN")
    if not case.get("name") and mapped in {"TIMEOUT", "INTERRUPTED", "REPORT_ERROR", "PYTHON_COMPATIBILITY"}:
        label = mapped
    hint = case.get("file") or (previous or {}).get("nodeid") or (case.get("name") if phase == "collection" else None)
    return Failure(
        test_name=case.get("name"), classname=case.get("classname"),
        file_hint=hint.split("::", 1)[0] if isinstance(hint, str) else None,
        error_type=label, error_message=message or None, phase=phase,
        categories=tuple(dict.fromkeys(categories)), frames=_frames(trace), evidence=tuple(facts),
        result_id=case.get("id"), stack_trace=trace or None,
    )


def _identity(case: dict) -> tuple:
    return case.get("name"), case.get("classname"), case.get("status")


def _collection_key(path: str) -> str:
    return path.removesuffix(".py").replace("\\", "/").replace("/", ".")


class FailureAnalyzer:
    def __init__(self, store: AnalysisStore) -> None:
        self.store = store

    def _runtime(self, analysis: dict) -> dict:
        runtime = analysis["options"].get("execution", {}).get("environment")
        if isinstance(runtime, dict):
            keys = ("java_version", "build_tool") if analysis["project"].get("language") == "java" else (
                "python_version", "pytest_version", "source",
            )
            return {key: runtime.get(key) for key in keys}
        for artifact in analysis["artifacts"]:
            if artifact["filename"] != "environment.json" or artifact["execution_id"] is not None:
                continue
            try:
                text = self.store.read_artifact(analysis["id"], artifact["id"], max_bytes=1024 * 1024)
                data = json.loads(text)
                return {"python_version": data["python"], "pytest_version": data["pytest"], "source": "benchmark"}
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, RecursionError):
                break
        return {}

    def analyze(self, analysis: dict, execution: dict) -> tuple[list[Failure], list[str], dict]:
        runtime = self._runtime(analysis)
        details = execution.get("details", {}) if execution["framework"] == "junit" else {}
        runtime = details.get("environment", runtime)
        artifacts = {}
        warnings = []
        for entry in analysis["artifacts"]:
            name = entry["filename"]
            if entry["execution_id"] != execution["id"] or name not in _ARTIFACT_LIMITS:
                continue
            try:
                raw = self.store.read_artifact(analysis["id"], entry["id"], max_bytes=_ARTIFACT_LIMITS[name])
                artifacts[name] = (raw.decode("utf-8-sig"), entry["id"])
            except (OSError, RuntimeError, ValueError):
                warnings.append(f"Artefact {name} inaccessible ou non vérifié.")
        structured = {}
        collected_modules = {}
        for name in ("junit.xml", "collection.junit.xml"):
            if name not in artifacts:
                continue
            try:
                raw, aid = artifacts[name]
                root = parse_junit(raw)
                cases = junit_cases(root)
                for case, element in zip(cases, root.iter("testcase"), strict=True):
                    data = asdict(case) | {"file": element.get("file")}
                    entry = (data, ("junit", aid))
                    structured.setdefault(_identity(data), entry)
                    if case.status == "error" and case.error == "collection failure" and not case.classname:
                        # Pytest's JUnit collector converts file paths into dotted names.
                        collected_modules.setdefault(_collection_key(case.name), []).append(entry)
            except (ElementTree.ParseError, ValueError, KeyError, RecursionError):
                warnings.append(f"Rapport {name} invalide.")

        index = {}
        if "pytest.json" in artifacts:
            try:
                raw, aid = artifacts["pytest.json"]
                failures = json.loads(raw)["failures"]
                for row in failures:
                    node = row["nodeid"]
                    if isinstance(node, str):
                        index.setdefault(node.rsplit("::", 1)[-1], []).append((row, aid))
            except (KeyError, TypeError, ValueError, RecursionError):
                warnings.append("Rapport de collecte du benchmark invalide.")

        records = execution["test_cases"]
        failed = []
        for case in records:
            if case["status"] not in {"failed", "error"}:
                continue
            match = structured.get(_identity(case))
            if match is None and case["status"] == "error" and not case.get("classname") and case["name"].endswith(".py"):
                aliases = collected_modules.get(_collection_key(case["name"]), [])
                if len(aliases) == 1:
                    match = aliases[0]
            failed.append((case, match))
        if not records:
            failed = [(row, (row, evidence)) for row, evidence in structured.values()
                      if row["status"] in {"failed", "error"}]
        if not failed and not records and not structured and index:
            failed = [
                ({"name": row["nodeid"], "status": "error" if row.get("phase") == "collection" else "failed",
                  "error": row.get("message"), "stack_trace": row.get("traceback")}, None)
                for rows in index.values() for row, _ in rows
            ]
        if not failed and execution["status"] != "passed":
            failed.append(({"error": execution["error"], "status": "error"}, None))
        if not structured and failed:
            warnings.append("Rapport JUnit exploitable absent. Le diagnostic utilise les résultats enregistrés disponibles.")
        run = analysis["options"].get("execution", {}) | details
        if execution["status"] == "timeout":
            run = run | {"error_kind": "timeout"}
        elif execution["status"] == "cancelled":
            run = run | {"error_kind": "cancelled"}
        elif execution["status"] == "environment_error" and not run.get("error_kind"):
            run = run | {"error_kind": "environment_error"}
        logs = {key.split(".")[0]: val for key, val in artifacts.items() if key in {"stdout.txt", "stderr.txt"}}
        result = []
        for case, match in failed:
            previous = index.get((case.get("name") or "").rsplit("::", 1)[-1], [])
            benchmark, aid = previous[0] if len(previous) == 1 else (None, None)
            evidence = None
            if match is not None:
                junit, evidence = match
                case = {key: value or junit.get(key) for key, value in case.items()} | {"file": junit.get("file")}
            if aid is not None and evidence is None:
                evidence = ("pytest_json", aid)
            result.append(_failure(case, evidence, benchmark, run, logs, runtime, single=len(failed) == 1))
        return result, warnings, runtime
