"""Execute tests against the current state of an external project."""

import json
import math
import os
import re
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4
from xml.etree import ElementTree

from testrepair.analysis.diagnostic_inputs import INPUTS_FILENAME, DiagnosticInputs
from testrepair.analysis.git_analyzer import GitAnalyzer
from testrepair.analysis.inspection import require_external_directory
from testrepair.analysis.java_evidence import JavaInputs, JavaObservation, observe_java, snapshot_java_sources
from testrepair.analysis.project_detector import ProjectDetector, ProjectInfo
from testrepair.analysis.pytest_evidence import PytestObservation, read_observations
from testrepair.analysis.requirements import DEFAULT_GLOBS, RequirementsCollection, RequirementsCollector
from testrepair.persistence import AnalysisStore, CaseRecord
from testrepair.persistence.database import storage_directory
from testrepair.persistence.junit import junit_cases, parse_junit
from testrepair.ai.configuration import provider_redactor
from testrepair.redaction import SecretRedactor

from .external_process import ChildResult, child_environment, run_child
from .control import progress
from .external_junit import JavaEnvironment, JavaTestRequest, java_environment, maven_repository, report_signatures, select_java
from .java_reports import classify_build, collect_java_reports
from .project_python import PythonEnvironment, python_command, select_python
from .result_writer import write_json, write_text
from .workspace import ControlledWorkspace, workspace_exclusions, workspace_fingerprint

_WORKER = Path(__file__).with_name("external_pytest_worker.py").resolve()
_REPORT_LIMIT = 16 * 1024 * 1024
_SENSITIVE_ENV = re.compile(
    r"token|secret|password|passwd|passphrase|api.?key|credential|private.?key|access.?key|"
    r"connection.?string|authorization|cookie|database_url",
    re.IGNORECASE,
)


def execution_redactor() -> SecretRedactor:
    return provider_redactor(extra_secrets=(value for key, value in os.environ.items() if _SENSITIVE_ENV.search(key)))


@dataclass
class _TestStage:
    process: ChildResult
    collected: int | None = None
    collection_errors: list[CaseRecord] = field(default_factory=list)
    cases: list[CaseRecord] = field(default_factory=list)
    xml: str | None = None
    report_issue: str | None = None
    observations: list[PytestObservation] | None = None
    details: dict = field(default_factory=dict)


@dataclass(frozen=True)
class _Outcome:
    environment: PythonEnvironment | JavaEnvironment
    status: str
    issue: str | None = None
    error: str | None = None
    collection: _TestStage | None = None
    execution: _TestStage | None = None
    requirements: RequirementsCollection | None = None
    java_observations: list[JavaObservation] = field(default_factory=list)

    @property
    def cases(self) -> list[CaseRecord]:
        stage = self.execution or self.collection
        if stage is None:
            return []
        if stage.collection_errors:
            return stage.collection_errors
        return stage.cases if self.execution is not None else []


def _selected_test(root: Path, selection: str | None) -> str | None:
    if selection is None:
        return None
    path, separator, node = selection.partition("::")
    try:
        if not path or (separator and not node):
            raise ValueError()
        target = (root / path).resolve(strict=True)
        if not target.is_relative_to(root) or not (target.is_dir() or target.is_file()):
            raise ValueError()
    except (OSError, RuntimeError, ValueError):
        raise ValueError("--test-path must select an existing file or directory inside the project.") from None
    return f"{target}{separator}{node}"


def _read_report(path: Path) -> str:
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise FileNotFoundError()
    with path.open("rb") as stream:
        data = stream.read(_REPORT_LIMIT + 1)
    if len(data) > _REPORT_LIMIT:
        raise ValueError("Report exceeds the size limit.")
    return data.decode("utf-8-sig")


def _collection(path: Path, redact: SecretRedactor) -> tuple[int | None, list[CaseRecord], list[PytestObservation] | None]:
    try:
        result = json.loads(_read_report(path))
        collected = result["collected"]
        if collected is not None and (type(collected) is not int or collected < 0):
            raise ValueError()
        errors = []
        for item in result["errors"]:
            if not isinstance(item["name"], str):
                raise ValueError()
            errors.append(CaseRecord(
                name=redact.text(item["name"]), status="error",
                error=redact.optional(item["error"]), stack_trace=redact.optional(item["stack_trace"]),
                exception_type=redact.optional(item["exception_type"]),
            ))
        observations = read_observations(result["observations"], redact) if "observations" in result else None
        return collected, errors, observations
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        return None, [], None


def _record_junit(stage: _TestStage, root: ElementTree.Element, redact: SecretRedactor) -> None:
    for node in root.iter():
        node.text = redact.optional(node.text)
        node.tail = redact.optional(node.tail)
        for key, value in node.attrib.items():
            node.attrib[key] = redact.text(value)
    stage.cases = junit_cases(root)
    stage.xml = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")


def _junit(stage: _TestStage, path: Path, redact: SecretRedactor) -> None:
    try:
        _record_junit(stage, parse_junit(_read_report(path)), redact)
    except FileNotFoundError:
        stage.report_issue = "missing_junit_xml"
    except (OSError, KeyError, ValueError, ElementTree.ParseError, RecursionError):
        stage.report_issue = "invalid_junit_xml"


def _run_pytest(
    root: Path, interpreter: str, selected: str | None, scratch: Path,
    timeout: float, redact: SecretRedactor, *, collect_only: bool, controlled: bool = False,
    capture_evidence: bool = False, private_profile: bool = False,
) -> _TestStage:
    scratch.mkdir()
    report = scratch / "collection.json"
    xml = scratch / "junit.xml"
    flags = [
        "-p", "no:cacheprovider", f"--basetemp={scratch / 'pytest-tmp'}",
        f"--log-file={scratch / 'pytest.log'}", f"--confcutdir={root}", f"--junitxml={xml}",
    ]
    if collect_only:
        flags.append("--collect-only")
    if selected is not None:
        flags.extend(("--", selected))
    capture = ["--capture-diagnostic-evidence"] if capture_evidence else []
    process = run_child(
        python_command(interpreter, str(_WORKER), str(report), *capture, *flags),
        cwd=root, env=child_environment(
            Path(interpreter), scratch, workspace=root if controlled else None, private_profile=private_profile,
        ),
        timeout=timeout,
    )
    collected, errors, observations = _collection(report, redact)
    stage = _TestStage(process, collected, errors, observations=observations)
    _junit(stage, xml, redact)
    return stage


def _phase_issue(stage: _TestStage, timeout: float, *, collection: bool) -> tuple[str, str, str] | None:
    child = stage.process
    phase = "collection" if collection else "execution"
    if child.stop_reason == "timeout":
        return "timeout", "timeout", f"The pytest {phase} exceeded the {timeout:g} second budget."
    if child.stop_reason == "cancelled":
        return "cancelled", "cancelled", f"The pytest {phase} was interrupted."
    if child.stop_reason == "launch_error":
        return "environment_error", "launch_error", f"Could not launch pytest. {child.error or ''}".strip()
    if stage.collection_errors or (child.returncode not in ({0} if collection else {0, 1})):
        exceptions = {case.exception_type for case in stage.collection_errors}
        output = child.stdout + "\n" + child.stderr
        if "ModuleNotFoundError" in exceptions or re.search(r"(?m)^\s*(?:E\s+)?ModuleNotFoundError:", output):
            return "environment_error", "missing_dependency", "pytest could not import a required Python module. See the collection details."
        if "ImportError" in exceptions or re.search(r"(?m)^\s*(?:E\s+)?ImportError:", output):
            return "environment_error", "import_error", "pytest reported an import error. See the collection details."
        if stage.collection_errors:
            return "collection_error", "collection_error", "pytest could not collect the selected tests."
        if child.returncode == 2:
            return "cancelled", "cancelled", f"pytest interrupted the {phase}."
        if child.returncode == 5:
            return "no_tests", "no_tests", "pytest found no tests for the current selection."
        return "environment_error", "pytest_error", f"pytest {phase} stopped with code {child.returncode}."
    if collection and stage.collected is None:
        return "report_error", "invalid_collection_report", "pytest produced no usable structured collection report."
    if collection and stage.collected == 0:
        return "no_tests", "no_tests", "pytest found no tests for the current selection."
    if not collection and (stage.report_issue is not None or not stage.cases):
        problem = stage.report_issue or "invalid_junit_xml"
        message = "pytest produced no JUnit XML report." if problem == "missing_junit_xml" else "pytest produced an invalid or empty JUnit XML report."
        return "report_error", problem, message
    return None


def _execute_python(
    project: ProjectInfo, explicit: Path | None, selected: str | None, scratch: Path,
    timeout: float, redact: SecretRedactor, *, workspace: Path | None = None, capture_evidence: bool = False,
    private_profile: bool = False,
) -> _Outcome:
    if project.language != "python":
        return _Outcome(PythonEnvironment(None, "unavailable"), "environment_error", "unsupported_project",
                        "No Python project markers were detected at the selected path.")
    env = select_python(project, explicit, scratch, cwd=workspace, private_profile=private_profile)
    if env.issue is not None:
        return _Outcome(env, "cancelled" if env.issue == "cancelled" else "environment_error", env.issue, env.error)
    root = workspace or Path(project.path)
    end = perf_counter() + timeout
    collection = _run_pytest(
        root, env.interpreter, selected, scratch / "collect", timeout, redact,
        collect_only=True, controlled=workspace is not None, private_profile=private_profile,
    )
    if issue := _phase_issue(collection, timeout, collection=True):
        return _Outcome(env, *issue, collection=collection)
    remaining = end - perf_counter()
    if remaining <= 0:
        return _Outcome(env, "timeout", "timeout", f"pytest reached the {timeout:g} second budget during collection.",
                        collection=collection)
    execution = _run_pytest(
        root, env.interpreter, selected, scratch / "execute", remaining, redact,
        collect_only=False, controlled=workspace is not None, capture_evidence=capture_evidence,
        private_profile=private_profile,
    )
    if issue := _phase_issue(execution, timeout, collection=False):
        return _Outcome(env, *issue, collection=collection, execution=execution)
    failed = execution.process.returncode == 1 or any(case.status in {"error", "failed"} for case in execution.cases)
    return _Outcome(
        env, "tests_failed" if failed else "tests_passed",
        error="pytest reported failing tests or test errors." if failed else None,
        collection=collection, execution=execution,
    )


def _execute_java(
    project: ProjectInfo, workspace: Path, explicit: Path | None, scratch: Path,
    timeout: float, redact: SecretRedactor, request: JavaTestRequest, *, original: Path | None = None,
) -> _Outcome:
    original = original or Path(project.path)
    tool = project.dependency_manager
    if not tool or project.java.status != "ready":
        return _Outcome(JavaEnvironment(tool), "environment_error", "build_configuration_error",
                        "Choose an unambiguous Java project with a valid build descriptor.")
    if request.module and request.module not in project.java.modules:
        return _Outcome(JavaEnvironment(tool), "environment_error", "build_configuration_error",
                        "The selected module was not found in the statically inspected build.")
    runtime = select_java(original, workspace, tool, explicit)
    if runtime.issue is not None:
        return _Outcome(runtime, "environment_error", runtime.issue, runtime.error)
    if request.selection and project.java.multi_module and tool == "gradle" and not request.module:
        return _Outcome(runtime, "environment_error", "test_discovery_error",
                        "Select the Gradle module with --java-module for a targeted multi-module run.")
    try:
        env = java_environment(runtime, scratch, original, workspace)
        command = runtime.command(request, scratch, maven_repository(original) if tool == "maven" else scratch)
        before = report_signatures(workspace)
    except (OSError, ValueError, RuntimeError) as exc:
        return _Outcome(runtime, "environment_error", "build_configuration_error", redact.text(str(exc)))
    process = run_child(
        command, cwd=workspace, env=env, timeout=timeout,
    )
    reports = collect_java_reports(workspace, before, tool, project.java.modules, redact)
    status, issue, error = classify_build(process, reports, request)
    compilation = "failed" if issue == "compilation_error" else (
        "passed" if request.compile_only and status == "tests_passed" else
        "reached_tests" if reports.cases else "unverified"
    )
    stage = _TestStage(
        process, collected=len(reports.cases), cases=reports.cases, xml=reports.xml,
        report_issue=issue if status == "report_error" else None, details={
            "language": "java", "build_tool": tool, "working_directory": str(workspace),
            "compilation": compilation, "request": asdict(request),
            "report_paths": reports.paths, "report_issues": reports.issues,
        },
    )
    return _Outcome(runtime, status, issue, error, execution=stage)


def _execute_copy(
    project: ProjectInfo, workspace: ControlledWorkspace, python: Path | None, java_home: Path | None,
    selection: str | None, scratch: Path, timeout: float, redact: SecretRedactor,
    collector: RequirementsCollector | None, java_request: JavaTestRequest | None,
) -> _Outcome:
    requirements = None
    try:
        progress("copying")
        with workspace:
            if collector is not None:
                try:
                    workspace.snapshot_sha256 = workspace_fingerprint(workspace.path)
                except (OSError, ValueError, RuntimeError):
                    workspace.snapshot_sha256 = None
                requirements = collector.collect(workspace.path, source_root=workspace.original)
            progress("testing")
            if project.language == "java":
                sources = snapshot_java_sources(workspace.path, project.java) if collector is not None else {}
                outcome = _execute_java(project, workspace.path, java_home, scratch, timeout, redact, java_request)
                observations = observe_java(workspace.path, sources, outcome.cases, redact) if sources else []
                return replace(outcome, requirements=requirements, java_observations=observations)
            selected = _selected_test(workspace.path, selection)
            outcome = _execute_python(
                project, python, selected, scratch, timeout, redact, workspace=workspace.path,
                capture_evidence=collector is not None,
            )
            return replace(outcome, requirements=requirements)
    except KeyboardInterrupt:
        status, error, message = "cancelled", "cancelled", "Workspace run interrupted."
    except (OSError, ValueError, RuntimeError) as exc:
        status, error, message = "environment_error", "workspace_error", str(exc)
    runtime = (
        JavaEnvironment(project.dependency_manager) if project.language == "java"
        else PythonEnvironment(None, "unavailable")
    )
    return _Outcome(runtime, status, error, message, requirements=requirements)


def _stage_data(stage: _TestStage | None) -> dict | None:
    if stage is None:
        return None
    return {
        "command": list(stage.process.command), "process_return_code": stage.process.returncode,
        "exit_code": stage.process.returncode if stage.process.stop_reason is None else None,
        "duration_seconds": round(stage.process.duration_seconds, 6), "stop_reason": stage.process.stop_reason,
        "collected": stage.collected, "junit_issue": stage.report_issue,
        **stage.details,
    }


def _save(
    folder: Path, run_id: str, analysis_id: str | None, project: dict, selection: str | None,
    outcome: _Outcome, started_at: str, elapsed: float, redact: SecretRedactor,
    *, workspace: ControlledWorkspace | None, git: dict,
) -> tuple[dict, dict[str, tuple[str, str]]]:
    artifacts = {}

    def destination(name: str) -> Path:
        path = folder / name
        if workspace is not None and path.resolve() != path:
            raise ValueError("Refusing to write an artifact through a linked destination.")
        return path

    def save_text(name: str, content: str, kind: str = "log", media_type: str = "text/plain") -> None:
        write_text(destination(name), content)
        artifacts[name] = (kind, media_type)

    stage = outcome.execution or outcome.collection
    save_text("stdout.txt", redact.text(stage.process.stdout) if stage else "")
    save_text("stderr.txt", redact.text(stage.process.stderr) if stage else "")
    if outcome.collection is not None and outcome.execution is not None:
        save_text("collection.stdout.txt", redact.text(outcome.collection.process.stdout))
        save_text("collection.stderr.txt", redact.text(outcome.collection.process.stderr))
    for report, name in ((outcome.collection, "collection.junit.xml"), (outcome.execution, "junit.xml")):
        if report is not None and report.xml is not None:
            # XML is already redacted per field before serialization.
            destination(name).write_text(report.xml, encoding="utf-8", newline="\n")
            artifacts[name] = ("junit_xml", "application/xml")

    environment = redact.value(asdict(outcome.environment))
    write_json(destination("environment.json"), environment)
    artifacts["environment.json"] = ("report", "application/json")
    artifacts["result.json"] = ("report", "application/json")
    cases = outcome.cases
    counts = Counter(case.status for case in cases)
    collection, execution = _stage_data(outcome.collection), _stage_data(outcome.execution)
    java = project["language"] == "java"
    framework = "junit" if java else "pytest"
    summary = redact.value({
        "kind": "external_junit" if java else "external_pytest",
        "schema_version": 1, "run_id": run_id, "analysis_id": analysis_id,
        "project": project, "environment": environment, "framework": framework,
        "test_path": selection, "technical_status": outcome.status, "error_kind": outcome.issue,
        "error": outcome.error, "collected": (
            collection["collected"] if collection else execution["collected"] if java and execution else None
        ),
        "total": len(cases), "passed": counts["passed"], "failed": counts["failed"],
        "skipped": counts["skipped"], "errors": counts["error"],
        "failed_tests": [case.name for case in cases if case.status in {"failed", "error"}],
        "test_cases": [asdict(case) for case in cases], "collection": collection, "execution": execution,
        "pytest_exit_code": execution["exit_code"] if execution and not java else None,
        "collection_exit_code": collection["exit_code"] if collection else None,
        "started_at": started_at, "finished_at": datetime.now(UTC).isoformat(),
        "duration_seconds": round(elapsed, 6), "result_path": str(folder / "result.json"),
        "artifacts": list(artifacts),
    })
    if workspace is not None:
        summary["workspace"] = redact.value({
            **workspace.metadata(), "language": project["language"], "framework": framework,
            "repository_type": git["repository_type"], "interpreter": environment.get("interpreter"),
            "build_tool": environment.get("build_tool"),
        })
        summary["git"] = git
    if java:
        summary["build_exit_code"] = execution["exit_code"] if execution else None
    write_json(destination("result.json"), summary)
    return summary, artifacts


def _persist_execution(
    store: AnalysisStore, analysis_id: str, outcome: _Outcome, folder: Path,
    summary: dict, artifacts: dict[str, tuple[str, str]], *, phase: str,
) -> tuple[int, str, dict[str, str]]:
    status = summary["technical_status"]
    execution_status = {
        "tests_passed": "passed", "tests_failed": "failed", "timeout": "timeout", "cancelled": "cancelled",
    }.get(status, "environment_error")
    stage = summary["execution"] or summary["collection"]
    execution_id = store.record_execution(
        analysis_id, phase=phase, framework=summary["framework"], status=execution_status,
        cases=outcome.cases, command=stage["command"] if stage else [],
        exit_code=stage["exit_code"] if stage else None, duration_seconds=summary["duration_seconds"],
        error=summary["error"], details={
            "language": summary["project"]["language"], "framework": summary["framework"],
            "build_tool": summary["project"].get("dependency_manager") if summary["framework"] == "junit" else None,
            "technical_status": status, "error_kind": summary["error_kind"],
            "environment": summary["environment"],
            "started_at": summary["started_at"], "finished_at": summary["finished_at"],
            "counts": {key: summary[key] for key in ("total", "passed", "failed", "errors", "skipped")},
            **(stage or {}),
        },
    )
    artifact_ids = {}
    for name, (kind, media_type) in artifacts.items():
        artifact_ids[name] = store.add_artifact(
            analysis_id, filename=name, kind=kind, media_type=media_type, execution_id=execution_id,
            content=(folder / name).read_text(encoding="utf-8"),
        )
    return execution_id, execution_status, artifact_ids


def _persist(
    store: AnalysisStore, analysis_id: str, outcome: _Outcome, folder: Path,
    summary: dict, options: dict, artifacts: dict[str, tuple[str, str]], inputs: DiagnosticInputs | None,
) -> None:
    execution_id, _, _ = _persist_execution(store, analysis_id, outcome, folder, summary, artifacts, phase="head")
    status = summary["technical_status"]
    if inputs is not None:
        store.add_artifact(
            analysis_id, filename=INPUTS_FILENAME, kind="diagnostic_context", media_type="application/json",
            execution_id=execution_id, content=inputs.model_dump_json(),
        )
    details = {key: value for key, value in summary.items() if key not in {"project", "test_cases"}}
    analysis_status = "cancelled" if status == "cancelled" else (
        "completed" if status in {"tests_passed", "tests_failed"} else "failed"
    )
    store.update_analysis(
        analysis_id, status=analysis_status, summary=status, error=summary["error"],
        options={**options, "execution": details},
    )


class ExternalTestRunner:
    def validation_stage(
        self, store: AnalysisStore, analysis_id: str, *, workspace: ControlledWorkspace,
        folder: Path, python: Path | None, selection: str | None, timeout: float,
        java: JavaTestRequest | None = None, java_home: Path | None = None, build_tool: str | None = None,
        original: Path | None = None,
    ) -> dict:
        workspace.verify_identity()
        project = ProjectDetector().detect(workspace.path, build_tool=build_tool)
        selected = java.selection if java else _selected_test(workspace.path, selection)
        started_at, started = datetime.now(UTC).isoformat(), perf_counter()
        folder.mkdir(mode=0o700)
        with TemporaryDirectory(prefix=".test-", dir=folder, ignore_cleanup_errors=True) as temporary:
            redact = execution_redactor()
            scratch = Path(temporary).resolve()
            if java:
                outcome = _execute_java(project, workspace.path, java_home, scratch, timeout, redact, java, original=original)
            else:
                outcome = _execute_python(project, python, selected, scratch, timeout, redact,
                                          workspace=workspace.path, private_profile=True)
        workspace.verify_identity()
        summary, artifacts = _save(
            folder, uuid4().hex, analysis_id, asdict(project), selection, outcome, started_at,
            perf_counter() - started, redact, workspace=workspace, git={"repository_type": "non_git"},
        )
        execution_id, status, artifact_ids = _persist_execution(
            store, analysis_id, outcome, folder, summary, artifacts, phase="validation",
        )
        return {
            "status": status, "execution_id": execution_id, "collection": summary["collection"],
            "execution": summary["execution"], "artifact_ids": artifact_ids, "cases": summary["test_cases"],
            "environment": summary["environment"], "error": summary["error"],
            "duration_seconds": summary["duration_seconds"], "error_kind": summary["error_kind"],
        }

    def run(
        self, path: Path | str, *, timeout: float = 60.0, test_path: str | None = None,
        python: Path | None = None, persist: bool = False, storage_dir: Path | None = None,
        results: Path | None = None,
        workspace_mode: str = "direct", keep_workspace: bool = False, exclude: tuple[str, ...] = (),
        default_excludes: bool = True, build_tool: str | None = None, java_home: Path | None = None,
        requirements_globs: tuple[str, ...] | None = None,
        required_language: str | None = None, java_test: str | None = None, java_module: str | None = None,
        integration_tests: bool = False, analysis_id: str | None = None,
        git_base: str | None = None, git_head: str | None = None,
    ) -> dict:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("The pytest timeout must be positive and finite.")
        if workspace_mode not in {"direct", "copy"}:
            raise ValueError("Invalid workspace mode.")
        if analysis_id is not None and not persist:
            raise ValueError("A reserved analysis requires persistence.")
        copy = workspace_mode == "copy"
        java_request = None
        if not copy and (keep_workspace or exclude or not default_excludes or build_tool or java_home
                         or java_test or java_module or integration_tests):
            raise ValueError("Workspace and Java options require --workspace copy.")
        patterns = workspace_exclusions(exclude)
        project = ProjectDetector().detect(path, build_tool=build_tool)
        if required_language is not None and project.language != required_language:
            raise ValueError(f"Expected a {required_language} project. Check the selected project root.")
        if project.language == "java":
            if not copy:
                raise ValueError("Java projects require --workspace copy.")
            if python is not None or test_path is not None:
                raise ValueError("Java uses --java-test. Omit --python and --test-path.")
            java_request = JavaTestRequest(java_test, java_module, integration_tests or (
                java_test is None and project.java.integration_tests
            ))
        elif java_home is not None or java_test is not None or java_module is not None or integration_tests:
            raise ValueError("Java build options require a Java project.")
        root = Path(project.path)
        selected = _selected_test(root, test_path)
        relative_selection = None
        if copy and selected is not None:
            selected_path, separator, node = selected.partition("::")
            relative_selection = f"{Path(selected_path).relative_to(root).as_posix()}{separator}{node}"
        git = GitAnalyzer().inspect(root, base=git_base, head=git_head, include_history=copy)
        if (git_base or git_head) and (not git.is_repository or git.comparison.status == "invalid_reference"):
            raise ValueError("Select resolvable Git references in the inspected project.")
        storage = storage_directory(storage_dir)
        output = (results.expanduser() if results is not None else storage / "results").resolve()
        require_external_directory(output, project.path, git, purpose="results")
        if persist:
            require_external_directory(storage, project.path, git, purpose="storage")
        redact = execution_redactor()
        collector = None
        globs = DEFAULT_GLOBS if requirements_globs is None else requirements_globs
        if persist and project.language in {"python", "java"}:
            collector = RequirementsCollector(globs, redact=redact)
        detected = redact.value(asdict(project))
        git_details = {
            "status": git.status, "branch": git.branch, "current_commit": git.current_commit,
            "working_tree_status": git.working_tree_status, "uses_current_files": True,
        }
        if copy:
            repository_type = {True: "git", False: "non_git", None: "unknown"}[git.is_repository]
            git_details.update(
                repository_type=repository_type, repository_root=git.repository_root,
                base_ref=git.comparison.base_ref, head_ref=git.comparison.head_ref or git.current_commit,
                confidence_reduced=git.confidence_reduced,
                local_changes=[asdict(change) for change in git.local_changes], untracked_files=git.untracked_files,
            )
            if analysis_id is not None or git_base or git_head:
                git_details["comparison"] = asdict(git.comparison)
        git_details = redact.value(git_details)
        options = redact.value({
            "operation": "run-project", "project": detected, "git": git_details,
            "pytest_timeout": timeout, "test_path": selected,
            **({"java_request": asdict(java_request)} if java_request else {}),
        })
        with (AnalysisStore(storage, redact=redact) if persist else nullcontext()) as store:
            if store is not None:
                head_ref = git.comparison.head_ref or git.current_commit
                if analysis_id is None:
                    analysis_id = store.create_analysis(
                        root, name=detected["name"], status="running", language=project.language,
                        framework="junit" if project.language == "java" else "pytest",
                        build_tool=project.dependency_manager, base_ref=git.comparison.base_ref, head_ref=head_ref,
                        working_tree_status=git.working_tree_status, options=options,
                    )
                else:
                    reserved = store.get_analysis(analysis_id)
                    if (reserved["origin"] != "external" or reserved["status"] != "pending"
                            or reserved["project"]["local_path"] != redact.text(str(root)) or reserved["test_executions"]):
                        raise ValueError("The reserved analysis does not match this project and operation.")
                    store.update_analysis(
                        analysis_id, status="running", options=options, base_ref=git.comparison.base_ref,
                        head_ref=head_ref, working_tree_status=git.working_tree_status,
                    )
            run_id = analysis_id or uuid4().hex
            folder = output / run_id
            try:
                folder.mkdir(mode=0o700, parents=True)
                started_at, started = datetime.now(UTC).isoformat(), perf_counter()
                workspace = ControlledWorkspace(
                    root, folder / "workspace", patterns=patterns, default_excludes=default_excludes, keep=keep_workspace,
                ) if copy else None
                with TemporaryDirectory(prefix=".work-", dir=folder, ignore_cleanup_errors=copy) as temporary:
                    scratch = Path(temporary).resolve()
                    if workspace is None:
                        requirements = collector.collect(root) if collector is not None else None
                        outcome = _execute_python(
                            project, python, selected, scratch, timeout, redact, capture_evidence=collector is not None,
                        )
                        outcome = replace(outcome, requirements=requirements)
                    else:
                        outcome = _execute_copy(
                            project, workspace, python, java_home, relative_selection, scratch, timeout, redact,
                            collector, java_request,
                        )
                summary, artifacts = _save(
                    folder, run_id, analysis_id, detected, selected, outcome, started_at,
                    perf_counter() - started, redact, workspace=workspace, git=git_details,
                )
                if store is not None:
                    inputs = None
                    if collector is not None:
                        environment = outcome.environment
                        inputs = DiagnosticInputs(
                            language=project.language,
                            workspace_mode=workspace_mode, commit=git.current_commit,
                            working_tree_status=git.working_tree_status,
                            test_selection=java_request.selection if java_request else relative_selection if copy else selected,
                            default_excludes=default_excludes, exclude_patterns=list(patterns),
                            interpreter=environment.interpreter if not java_request else None,
                            python_version=environment.python_version if not java_request else None,
                            pytest_version=environment.pytest_version if not java_request else None, requirements_globs=list(globs),
                            requirements=outcome.requirements, diff=git.comparison if copy else None,
                            repository_subdirectory=git.project_subdirectory,
                            pytest_observations=outcome.execution.observations if outcome.execution else None,
                            snapshot_sha256=workspace.snapshot_sha256 if workspace else None,
                            java=JavaInputs(
                                build_tool=environment.build_tool, java_home=environment.java_home,
                                java_version=environment.java_version, launcher=environment.launcher,
                                integration_tests=java_request.integration, module=java_request.module,
                                observations=outcome.java_observations,
                            ) if java_request else None,
                        )
                    _persist(store, analysis_id, outcome, folder, summary, options, artifacts, inputs)
                return summary
            except BaseException as exc:
                if store is not None:
                    status = "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed"
                    store.update_analysis(analysis_id, status=status, error=redact.text(str(exc) or type(exc).__name__))
                raise
