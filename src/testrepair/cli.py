"""Command-line entry points for scenario runs, reports and local history."""

import argparse
import json
import math
import subprocess
import sys
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError

from contracts.models import ModelSettings, RunResult

from .ai.configuration import ProviderConfiguration
from .analysis.diagnostic_service import DiagnosticService
from .analysis.inspection import inspect_project
from .analysis.project_detector import ProjectDetector
from .application import diagnose_analysis, run_analysis
from .evaluation.report_cli import add_report_arguments, run_report
from .persistence import AnalysisNotFound, AnalysisStore
from .persistence.benchmark import BenchmarkRecording
from .persistence.database import storage_directory
from .pipeline.demo import demo_analyze
from .pipeline.external_runner import execution_redactor
from .pipeline.runner import list_scenarios, run_scenario, verify_scenario
from .pipeline.scenarios import SCENARIO_ID
from .redaction import SecretRedactor
from .doctor import doctor
from .repair.cli import add_repair_arguments, is_repair_command, repair_command
from .persistence.models import ANALYSIS_ORIGINS, ANALYSIS_STATES

COMPLETED = {"no_failure", "no_patch", "tests_passed"}
STORAGE_ERRORS = (OSError, ValueError, SQLAlchemyError, CommandError, AnalysisNotFound)


def _positive_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite number")
    return number


def _scenario_id(value: str) -> str:
    if not SCENARIO_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a scenario ID of the form S01")
    return value


def _scenario_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--scenarios", type=Path, default=Path("scenarios"))
    parser.add_argument("--pytest-timeout", type=_positive_number, default=30.0)
    parser.add_argument("--persist", action="store_true", help="record pytest benchmark activity in SQLite")
    _storage_option(parser)


def _storage_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--storage-dir", type=Path, help="directory for SQLite and artifacts")


def _run_options(parser: argparse.ArgumentParser) -> None:
    _scenario_options(parser)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--backend", choices=("simulated", "ai"), default="simulated")
    parser.add_argument("--variant", choices=("P1", "P2"), default="P1")
    parser.add_argument("--model")
    parser.add_argument("--provider-timeout", type=_positive_number, default=60.0)
    parser.add_argument("--max-attempts", type=int, choices=(1, 2), default=2)


def _show_run(result: RunResult, results: Path) -> None:
    print(
        f"{result.scenario_id}  {result.diagnosis or '-'}  {result.technical_status}"
        f"  attempt={result.attempt}  {results / result.run_id / 'result.json'}"
    )
    if result.error:
        print(f"  {SecretRedactor().text(result.error)}", file=sys.stderr)


def _summary(results: Path, storage_dir: Path | None = None) -> int:
    single = results / "result.json"
    reports = [single] if single.is_file() else sorted(results.glob("*/result.json"))
    if not reports:
        print(f"No run results found in {results}", file=sys.stderr)
        return 1
    rows = [(path, json.loads(path.read_text(encoding="utf-8"))) for path in reports]
    ids = list(dict.fromkeys(
        row.get("analysis_id") or row.get("run_id") for _, row in rows
        if row.get("analysis_id") or row.get("run_id")
    ))
    counts = {}
    directory = storage_directory(storage_dir)
    if ids and (directory / "testrepair.db").is_file():
        try:
            with AnalysisStore(directory) as store:
                counts = store.diagnostic_counts(ids)
        except STORAGE_ERRORS:
            print("Diagnostic counts are unavailable from SQLite.", file=sys.stderr)
    totals = Counter()
    for path, data in rows:
        totals[data["technical_status"]] += 1
        count = counts.get(data.get("analysis_id") or data.get("run_id"))
        suffix = f"  diagnostics={count}" if count is not None else ""
        if data.get("kind") in {"external_pytest", "external_junit"}:
            print(execution_redactor().text(
                f'{data["project"]["name"]}  {data["technical_status"]}  collected={data["collected"]}  '
                f'passed={data["passed"]}  failed={data["failed"]}  skipped={data["skipped"]}  '
                f'errors={data["errors"]}{suffix}  {path}',
            ))
        else:
            print(f'{data["scenario_id"]}  {data["diagnosis"] or "-"}  {data["technical_status"]}{suffix}  {path}')
    print(f"{len(reports)} run(s)")
    for status, count in sorted(totals.items()):
        print(f"{status}  {count}")
    return 0


def _history_command(args: argparse.Namespace) -> int:
    with AnalysisStore(args.storage_dir) as store:
        if args.command == "show":
            print(json.dumps(store.get_analysis(args.analysis_id), indent=2))
            return 0
        rows = store.history(limit=args.limit, offset=args.offset, project=args.project, status=args.status,
                             origin=args.origin, order=args.order)
        if args.json:
            print(json.dumps(rows, indent=2))
        elif rows:
            for row in rows:
                fields = [row["id"], row["status"], row["origin"], row["project"]["name"], row["created_at"]]
                if row["failure_diagnostic_count"]:
                    fields.append(f'diagnostics={row["failure_diagnostic_count"]}')
                fields.append(row["project"]["local_path"])
                if row["execution_status"]:
                    fields.append(f'pytest_or_junit={row["execution_status"]}')
                if row["diagnosis_categories"] or row["diagnostic_status"]:
                    fields.append("diagnosis=" + (",".join(row["diagnosis_categories"]) or row["diagnostic_status"]))
                if patch := row["patch_status"]:
                    fields.append(f'patch={patch["id"]}:{patch["review"]}/{patch["application"]}')
                if row["validation_status"]:
                    fields.append(f'validation={row["validation_status"]}')
                print(*fields, sep="\t")
        else:
            print("No analyses in the configured storage.")
    return 0


def _project_command(args: argparse.Namespace) -> int:
    project = ProjectDetector().detect(args.project_path, build_tool=args.build_tool)
    if args.command == "detect":
        data = SecretRedactor().value(asdict(project))
        code = 0
    else:
        data, code = inspect_project(project, base=args.base, head=args.head, directory=args.storage_dir)
    print(json.dumps(data, indent=2))
    return code


def _run_project_command(args: argparse.Namespace) -> int:
    result = run_analysis(
        args.project_path, timeout=args.pytest_timeout, test_path=args.test_path, python=args.python,
        diagnose=args.diagnose,
        diagnostic_options={"backend": args.backend, "ai_timeout": args.ai_timeout, "model": args.model,
                            "base_analysis_id": getattr(args, "base_analysis_id", None)},
        persist=args.persist or args.diagnose or args.requirements_glob is not None,
        storage_dir=args.storage_dir, results=args.results,
        workspace_mode=args.workspace, keep_workspace=args.keep_workspace, exclude=tuple(args.exclude),
        default_excludes=not args.no_default_excludes, build_tool=args.build_tool, java_home=args.java_home,
        java_test=getattr(args, "java_test", None), java_module=getattr(args, "java_module", None),
        integration_tests=getattr(args, "integration_tests", False),
        requirements_globs=tuple(args.requirements_glob) if args.requirements_glob else None,
    )
    print(json.dumps(result, indent=2))
    status = result["technical_status"]
    if status in {"tests_passed", "timeout", "cancelled"}:
        return {"tests_passed": 0, "timeout": 124, "cancelled": 130}[status]
    if result["kind"] == "external_junit":
        return 5 if status == "no_tests" else 1
    code = result["pytest_exit_code"] or result["collection_exit_code"]
    return code if code in {1, 2, 3, 4, 5} else 1


def _diagnostic_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--backend", choices=("deterministic", "ai"), default="deterministic",
                        help="root-cause diagnostic backend (default: deterministic)")
    parser.add_argument("--ai-timeout", "--provider-timeout", type=_positive_number, default=60.0,
                        help="maximum time per provider in seconds")
    parser.add_argument("--model", help="model override for the first configured provider")


def _external_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("project_path", type=Path)
    parser.add_argument("--pytest-timeout", "--timeout", type=_positive_number, default=60.0,
                        help="test time budget in seconds (default: 60)")
    parser.add_argument("--test-path", help="test file, directory, or pytest node ID inside the project")
    parser.add_argument("--python", type=Path, help="path to the Python interpreter")
    parser.add_argument("--keep-workspace", action="store_true", help="retain the copy after the run")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                        help="exclude a project-relative glob from the copy (repeatable)")
    parser.add_argument("--no-default-excludes", action="store_true", help="include caches and virtualenv files in the copy")
    parser.add_argument("--results", type=Path, help="directory for exported results and artifacts")
    parser.add_argument("--requirements-glob", action="append",
                        help="override documentation paths to capture, repeatable (implies --persist)")
    _diagnostic_options(parser)
    _storage_option(parser)


def _java_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--build-tool", choices=("maven", "gradle"), help="select a Java build descriptor")
    parser.add_argument("--java-home", type=Path, help="path to an installed JDK for a Java build")
    parser.add_argument("--java-test", help="JUnit class or fully qualified Class#method")
    parser.add_argument("--java-module", help="module path for a targeted JUnit execution")
    parser.add_argument("--integration-tests", action="store_true", help="run Failsafe or the Gradle integrationTest task")


def _doctor_command(args: argparse.Namespace) -> int:
    result = doctor(args.project_path, directory=args.storage_dir)
    checks = result["checks"]
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f'Storage  {result["storage_directory"]}')
        for name, check in checks.items():
            print(f'{check["status"]:<15} {name:<18} {check["detail"]}')
            for provider, state in check.get("providers", {}).items():
                print(f'{"":15} {provider:<18} {state["status"]} · {state["detail"]}')
    return int(any(check["status"] == "ERROR" for check in checks.values()))


def _diagnose(analysis_id: str, args: argparse.Namespace) -> dict:
    return diagnose_analysis(
        analysis_id, storage_dir=args.storage_dir, execution_id=getattr(args, "execution_id", None),
        backend=args.backend, ai_timeout=args.ai_timeout, model=args.model,
        base_analysis_id=getattr(args, "base_analysis_id", None),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TestRepair AI project inspection and benchmark runner")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("run", help="run a single scenario")
    one.add_argument("scenario", type=_scenario_id)
    _run_options(one)
    many = commands.add_parser("run-all", help="run all scenarios in a directory")
    _run_options(many)
    verify = commands.add_parser("verify", help="check that old tests pass before and fail after")
    verify.add_argument("scenario", type=_scenario_id, nargs="?")
    _scenario_options(verify)
    summary = commands.add_parser("summary", help="summarize technical results")
    summary.add_argument("results", type=Path, nargs="?", default=Path("results"))
    _storage_option(summary)
    report = commands.add_parser("report", help="evaluate benchmark runs or show a saved diagnostic report")
    add_report_arguments(report, include_analysis=True)
    report.add_argument("saved_analysis_id", nargs="?", help="saved analysis to report with its executions and repair history")
    report.add_argument("--execution-id", type=int, help="select a test execution for the saved analysis")
    _storage_option(report)
    history = commands.add_parser("history", help="list persisted analyses")
    _storage_option(history)
    history.add_argument("--limit", type=int, help="maximum number of analyses to show")
    history.add_argument("--offset", type=int, default=0, help="number of matching analyses to skip")
    history.add_argument("--project", help="literal substring of the project name or local path")
    history.add_argument("--status", choices=ANALYSIS_STATES, help="filter by saved analysis status")
    history.add_argument("--origin", choices=ANALYSIS_ORIGINS, help="filter by project origin")
    history.add_argument("--order", choices=("newest", "oldest"), default="newest", help="order analyses by date")
    history.add_argument("--json", action="store_true", help="emit JSON instead of one line per analysis")
    show = commands.add_parser("show", help="show a persisted analysis, results and artifacts as JSON")
    _storage_option(show)
    show.add_argument("analysis_id")
    detect = commands.add_parser("detect", help="detect an external Python or Java project as JSON")
    detect.add_argument("project_path", type=Path)
    detect.add_argument("--build-tool", choices=("maven", "gradle"), help="select a Java build descriptor")
    inspect = commands.add_parser("inspect", help="read project and Git metadata and save the inspection as JSON")
    inspect.add_argument("project_path", type=Path)
    inspect.add_argument("--base", help="base commit or Git reference")
    inspect.add_argument("--head", help="target commit or Git reference (defaults to HEAD)")
    inspect.add_argument("--build-tool", choices=("maven", "gradle"), help="select a Java build descriptor")
    _storage_option(inspect)
    external = commands.add_parser(
        "run-project", help="test a trusted external Python or Java project",
        description="Run tests directly or in a separate copy. Tests and build scripts use your account's permissions.",
    )
    _external_options(external)
    external.add_argument("--workspace", choices=("direct", "copy"), default="direct",
                          help="use the project directory (default) or a controlled copy")
    _java_options(external)
    external.add_argument("--persist", action="store_true", help="record the run and artifacts in SQLite")
    external.add_argument("--diagnose", action="store_true", help="save the run and diagnose its failures")
    analyze = commands.add_parser(
        "analyze", help="run and diagnose a trusted Python or Java project in a controlled copy",
        description="Run tests in a copy and save a diagnosis. The code executes with your account's permissions.",
    )
    _external_options(analyze)
    _java_options(analyze)
    analyze.set_defaults(persist=True, diagnose=True, workspace="copy")
    analyze.add_argument("--base-analysis-id", help="compare with a saved test baseline for the same project")
    environment = commands.add_parser("doctor", help="verify the local environment without executing project code")
    environment.add_argument("project_path", type=Path, nargs="?", help="inspect project markers at this path")
    environment.add_argument("--json", action="store_true", help="emit checks as JSON")
    _storage_option(environment)
    diagnose = commands.add_parser("diagnose", help="diagnose a saved test execution")
    diagnose.add_argument("analysis_id")
    diagnose.add_argument("--execution-id", type=int, help="select the exact test execution")
    diagnose.add_argument("--base-analysis-id", help="compare with a saved test baseline for the same project")
    diagnose.add_argument("--summary", action="store_true", help="display a short summary and save the full report")
    _diagnostic_options(diagnose)
    _storage_option(diagnose)
    add_repair_arguments(commands, report, storage_option=_storage_option, positive_number=_positive_number)
    args = parser.parse_args(argv)

    if args.command == "report":
        if args.saved_analysis_id is not None:
            if args.results is not None or (args.analysis_id is not None and args.analysis_id != args.saved_analysis_id):
                report.error("Choose a single analysis identifier or --results.")
            args.analysis_id = args.saved_analysis_id
            args.repair = True
        if args.analysis_id is None and args.results is None:
            report.error("Choose a saved analysis identifier or --results.")

    if args.command == "doctor":
        try:
            return _doctor_command(args)
        except (OSError, RuntimeError, ValueError) as exc:
            print(execution_redactor().text(str(exc)), file=sys.stderr)
            return 1

    if is_repair_command(args):
        try:
            return repair_command(args)
        except KeyboardInterrupt:
            print("The repair operation was interrupted.", file=sys.stderr)
            return 130
        except (*STORAGE_ERRORS, RuntimeError) as exc:
            print(execution_redactor().text(str(exc)), file=sys.stderr)
            return 1

    if args.command in {"run-project", "analyze"}:
        try:
            return _run_project_command(args)
        except KeyboardInterrupt:
            print("The project run was interrupted.", file=sys.stderr)
            return 130
        except (*STORAGE_ERRORS, RuntimeError) as exc:
            print(execution_redactor().text(str(exc)), file=sys.stderr)
            return 1

    if args.command == "diagnose" or (args.command == "report" and args.analysis_id is not None):
        try:
            if args.command == "diagnose":
                data = _diagnose(args.analysis_id, args)
                if args.summary:
                    print(data.get("summary", f'{data["diagnostic_count"]} diagnostic(s).'))
                    for category, count in data.get("business_categories", {}).items():
                        print(f"  {category}  {count}")
                    print(f'Analyse {data["analysis_id"]}, exécution {data["execution"]["id"]}.')
                    return 0
            else:
                with AnalysisStore(args.storage_dir) as store:
                    data = DiagnosticService(store).report(args.analysis_id, execution_id=args.execution_id)
            print(json.dumps(data, indent=2))
            return 0
        except STORAGE_ERRORS as exc:
            print(execution_redactor().text(str(exc)), file=sys.stderr)
            return 1

    if args.command in {"detect", "inspect"}:
        try:
            return _project_command(args)
        except STORAGE_ERRORS as exc:
            print(SecretRedactor().text(str(exc)), file=sys.stderr)
            return 1

    if args.command in {"history", "show"}:
        try:
            return _history_command(args)
        except STORAGE_ERRORS as exc:
            print(SecretRedactor().text(str(exc)), file=sys.stderr)
            return 1

    if args.command == "report":
        try:
            return run_report(args, report)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(exc, file=sys.stderr)
            return 1

    if args.command == "summary":
        try:
            return _summary(args.results, args.storage_dir)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(exc, file=sys.stderr)
            return 1

    scenario_id = getattr(args, "scenario", None)
    try:
        paths = [args.scenarios / scenario_id] if scenario_id else list_scenarios(args.scenarios)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1

    try:
        use_storage = args.persist or args.storage_dir is not None
        with (AnalysisStore(args.storage_dir) if use_storage else nullcontext()) as store:
            return _run_benchmark(args, paths, store)
    except STORAGE_ERRORS as exc:
        print(SecretRedactor().text(str(exc)), file=sys.stderr)
        return 1


def _run_benchmark(args: argparse.Namespace, paths: list[Path], store: AnalysisStore | None) -> int:
    failed = False
    backend = getattr(args, "backend", "simulated")
    for path in paths:
        try:
            with (BenchmarkRecording(store, backend) if store is not None else nullcontext()) as recording:
                if args.command == "verify":
                    before, after = verify_scenario(path, args.pytest_timeout, recording=recording)
                    valid = before.passed and not after.error and bool(after.failures)
                    status = "ok" if valid else "invalid"
                    detail = None
                    if not valid:
                        detail = before.error or after.error or "Expected passing baseline and failing target"
                        print(f"  {SecretRedactor().text(detail)}", file=sys.stderr)
                    if recording is not None:
                        recording.finish(success=valid, summary=status, error=detail)
                    print(f"{path.name}  before={before.summary.exit_code}  after={after.summary.exit_code}  {status}")
                    failed |= not valid
                    continue

                simulated = backend == "simulated"
                if simulated:
                    model = args.model or "simulated"
                else:
                    configuration = ProviderConfiguration()
                    model = args.model or configuration.model("groq", legacy=True)
                    model = SecretRedactor(extra_secrets=configuration.secrets).text(model)
                settings = ModelSettings(args.variant, model, args.provider_timeout)
                result = run_scenario(
                    path, settings, analyze=demo_analyze if simulated else None,
                    results_root=args.results, pytest_timeout=args.pytest_timeout,
                    max_attempts=args.max_attempts, recording=recording,
                )
                success = result.technical_status in COMPLETED
                if recording is not None:
                    recording.finish(success=success, summary=result.technical_status, error=result.error,
                                     run_directory=args.results / result.run_id)
                _show_run(result, args.results)
                failed |= not success
        except (*STORAGE_ERRORS, RuntimeError, subprocess.SubprocessError) as exc:
            print(SecretRedactor().text(f"{path.name}: {exc}"), file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
