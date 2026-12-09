"""Command-line entry points for the reviewed repair lifecycle."""

import json
import sys
from pathlib import Path

from testrepair.persistence import AnalysisStore
from testrepair.persistence.database import storage_directory
from testrepair.pipeline.external_runner import execution_redactor

from .reporting import export_patch, export_report, render_markdown, repair_report
from .service import RepairService


def add_repair_arguments(commands, report, *, storage_option, positive_number) -> None:
    patch = commands.add_parser("patch", help="generate, review and apply external repair proposals")
    actions = patch.add_subparsers(dest="patch_action", required=True)
    generate = actions.add_parser("generate", help="propose a scoped edit from a saved diagnosis")
    generate.add_argument("analysis_id")
    generate.add_argument("--diagnosis-id", help="choose the diagnosed test when multiple repairs are available")
    storage_option(generate)
    descriptions = {
        "show": "read the saved proposal as JSON", "review": "inspect the full diff and guardrails",
        "approve": "explicitly approve this proposal", "reject": "record rejection of this proposal",
        "export": "export the unified diff", "apply": "apply an approved proposal to a controlled copy",
    }
    for action, help_text in descriptions.items():
        parser = actions.add_parser(action, help=help_text)
        parser.add_argument("patch_id", type=int)
        storage_option(parser)
        if action in {"approve", "reject"}:
            parser.add_argument("--note", help="short local review note")
        if action == "export":
            parser.add_argument("--output", type=Path, help="new file outside the original project (default: stdout)")
    validate = commands.add_parser("validate", help="validate an applied patch with pytest or JUnit")
    validate.add_argument("patch_id", type=int)
    validate.add_argument("--trust-project", action="store_true", help="authorize trusted code to run with your account permissions")
    validate.add_argument("--timeout", type=positive_number, default=90, help="validation time budget in seconds")
    storage_option(validate)
    report.add_argument("--repair", action="store_true", help="show a saved external repair report")
    report.add_argument("--patch-id", type=int, help="select a proposal in the repair report")
    report.add_argument("--repair-output", "--output-dir", type=Path, help="export the report bundle to this directory")
    report.add_argument("--format", dest="report_format", choices=("json", "markdown"), help="saved report format on stdout")


def is_repair_command(args) -> bool:
    return args.command in {"patch", "validate"} or (
        args.command == "report" and (
            args.repair or args.patch_id is not None or args.repair_output is not None or args.report_format is not None
        )
    )


def _print(data: dict) -> None:
    print(json.dumps(data, indent=2))


def repair_command(args) -> int:
    if args.command == "report" and args.analysis_id is None:
        raise ValueError("Use --analysis-id to select a saved repair analysis.")
    storage = storage_directory(args.storage_dir)
    if not (storage / "testrepair.db").is_file():
        raise ValueError("No saved analyses in this storage directory.")
    with AnalysisStore(storage, redact=execution_redactor()) as store:
        service = RepairService(store)
        if args.command == "report":
            report = repair_report(store, args.analysis_id, patch_id=args.patch_id, execution_id=args.execution_id)
            if args.repair_output is not None:
                output = export_report(store, report, args.repair_output)
                _print({"analysis_id": args.analysis_id, "output_directory": str(output)})
            elif args.report_format == "markdown":
                sys.stdout.write(render_markdown(report))
            else:
                _print(report)
            return 0
        if args.command == "validate":
            validation = service.validate(args.patch_id, trust_project=args.trust_project, timeout=args.timeout)
            _print(validation)
            return {"passed": 0, "failed": 1, "environment_error": 3, "not_run": 3, "timeout": 124, "cancelled": 130}[
                validation["status"]
            ]
        if args.patch_action == "generate":
            data = service.generate(args.analysis_id, diagnosis_id=args.diagnosis_id)
            _print(data)
            return {"abstained": 3, "rejected": 4}.get(data.get("status"), 0)
        patch_id = args.patch_id
        if args.patch_action == "show":
            _print(service.show(patch_id))
        elif args.patch_action == "review":
            patch = service.show(patch_id)
            print(f"Patch {patch_id} · {patch['patch_type']} · {patch['review_status']}")
            print(patch["details"]["explanation"])
            print("\n".join(f"{check['code']}  {check['status']}  {check['detail']}" for check in patch["details"]["guardrails"]))
            sys.stdout.write("\n" + patch["diff"])
        elif args.patch_action in {"approve", "reject"}:
            _print(service.review(patch_id, approve=args.patch_action == "approve", note=args.note))
        elif args.patch_action == "export":
            if args.output is None:
                sys.stdout.write(service.show(patch_id)["diff"])
            else:
                _print({"patch_id": patch_id, "output_file": str(export_patch(store, patch_id, args.output))})
        elif args.patch_action == "apply":
            _print(service.apply(patch_id))
        return 0
