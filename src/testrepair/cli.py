"""Command-line entry points for scenario runs and technical reports."""

import argparse
import json
import math
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from contracts.models import ModelSettings, RunResult

from .evaluation.report_cli import add_report_arguments, run_report
from .pipeline.demo import demo_analyze
from .pipeline.runner import list_scenarios, run_scenario, verify_scenario
from .pipeline.scenarios import SCENARIO_ID

COMPLETED = {"no_failure", "no_patch", "tests_passed"}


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
        print(f"  {result.error}", file=sys.stderr)


def _summary(results: Path) -> int:
    single = results / "result.json"
    reports = [single] if single.is_file() else sorted(results.glob("*/result.json"))
    if not reports:
        print(f"No run results found in {results}", file=sys.stderr)
        return 1
    totals = Counter()
    for path in reports:
        data = json.loads(path.read_text(encoding="utf-8"))
        totals[data["technical_status"]] += 1
        print(f'{data["scenario_id"]}  {data["diagnosis"] or "-"}  {data["technical_status"]}  {path}')
    print(f"{len(reports)} run(s)")
    for status, count in sorted(totals.items()):
        print(f"{status}  {count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TestRepair AI experiment runner")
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
    report = commands.add_parser("report", help="evaluate runs and compare P1/P2")
    add_report_arguments(report)
    args = parser.parse_args(argv)

    if args.command == "report":
        try:
            return run_report(args, report)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(exc, file=sys.stderr)
            return 1

    if args.command == "summary":
        try:
            return _summary(args.results)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(exc, file=sys.stderr)
            return 1

    scenario_id = getattr(args, "scenario", None)
    try:
        paths = [args.scenarios / scenario_id] if scenario_id else list_scenarios(args.scenarios)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1

    failed = False
    for path in paths:
        try:
            if args.command == "verify":
                before, after = verify_scenario(path, args.pytest_timeout)
                valid = before.passed and not after.error and bool(after.failures)
                status = "ok" if valid else "invalid"
                print(f"{path.name}  before={before.summary.exit_code}  after={after.summary.exit_code}  {status}")
                if not valid:
                    detail = before.error or after.error or "Expected passing baseline and failing target"
                    print(f"  {detail}", file=sys.stderr)
                failed |= not valid
                continue

            simulated = args.backend == "simulated"
            model = args.model or ("simulated" if simulated else os.getenv("TESTREPAIR_MODEL", "gpt-4o-mini"))
            settings = ModelSettings(args.variant, model, args.provider_timeout)
            result = run_scenario(
                path, settings, analyze=demo_analyze if simulated else None,
                results_root=args.results, pytest_timeout=args.pytest_timeout,
                max_attempts=args.max_attempts,
            )
            _show_run(result, args.results)
            failed |= result.technical_status not in COMPLETED
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            print(f"{path.name}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
