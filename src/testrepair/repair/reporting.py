"""Read the persisted repair history and export a Markdown and JSON bundle."""

import json
import os
import re
from hashlib import sha256
from pathlib import Path, PureWindowsPath

from testrepair.analysis.git_analyzer import GitAnalyzer
from testrepair.analysis.inspection import require_external_directory
from testrepair.persistence import AnalysisStore
from testrepair.persistence.store import ArtifactReadError
from testrepair.pipeline.patch_guard import MAX_PATCH_BYTES
from testrepair.pipeline.workspace import workspace_identity

from .service import RepairService


def repair_report(
    store: AnalysisStore, analysis_id: str, *, patch_id: int | None = None, execution_id: int | None = None,
) -> dict:
    analysis = store.get_analysis(analysis_id)
    executions = analysis["test_executions"]
    if execution_id is not None and not any(row["id"] == execution_id for row in executions):
        raise ValueError("The selected execution does not belong to this analysis.")
    proposals = [
        row for row in analysis["patches"] if row["details"].get("workflow_version") == 1
        and (execution_id is None or row["details"]["target"]["execution_id"] == execution_id)
    ]
    if patch_id is None and proposals:
        patch_id = proposals[-1]["id"]
    patch = None
    if patch_id is not None:
        patch = next((row for row in proposals if row["id"] == patch_id), None)
        if patch is None:
            raise ValueError("The selected patch does not belong to this analysis or execution.")
        execution_id = patch["details"]["target"]["execution_id"]
    if execution_id is None and executions:
        execution_id = max(executions, key=lambda row: (row["phase"] == "head", row["id"]))["id"]
    diagnosis = next((row for row in analysis["failure_reports"] if row["execution"]["id"] == execution_id), None)
    limits_by_kind = {"repair_decision": 16 * 1024, "repair_diagnosis": 32 * 1024 * 1024, "patch": MAX_PATCH_BYTES}
    required = {}
    if patch is not None:
        required[patch["artifact_id"]] = ("proposed-fix.diff", "patch")
        required[patch["details"]["diagnosis_artifact_id"]] = ("diagnosis.json", "repair_diagnosis")
    entries = {row["id"]: row for row in analysis["artifacts"]}
    artifacts = []
    for identifier, row in entries.items():
        record = {key: row[key] for key in ("id", "filename", "kind", "execution_id", "size_bytes", "sha256")}
        try:
            data = store.read_artifact(analysis_id, identifier, max_bytes=limits_by_kind.get(row["kind"], 32 * 1024 * 1024))
        except ArtifactReadError as exc:
            record.update(status=exc.status, detail=str(exc))
        except (OSError, ValueError, RuntimeError):
            record.update(status="unreadable", detail="The artifact could not be verified.")
        else:
            record["status"] = "available"
            if identifier in required or row["kind"] == "repair_decision":
                record["_data"] = data
        artifacts.append(record)
    by_id = {item["id"]: item for item in artifacts}
    for identifier, (name, kind) in required.items():
        if identifier not in by_id:
            record = {"id": identifier, "filename": name, "kind": kind, "status": "missing",
                      "detail": "The referenced artifact is absent from the store."}
            artifacts.append(record)
            by_id[identifier] = record

    def read_json(record: dict) -> dict | None:
        data = record.pop("_data", None)
        if data is None:
            return None
        try:
            result = json.loads(data)
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except (UnicodeError, ValueError, RecursionError):
            record.update(status="corrupt", detail="The artifact is not a valid JSON object.")
            return None

    if patch is not None:
        diff_artifact = by_id[patch["artifact_id"]]
        diff_blob = diff_artifact.pop("_data", None)
        diff = None
        if diff_blob is not None:
            try:
                if sha256(diff_blob).hexdigest() != patch["details"]["diff_sha256"]:
                    raise ValueError()
                diff = diff_blob.decode("utf-8")
            except (ValueError, UnicodeError):
                diff_artifact.update(status="corrupt", detail="The artifact does not match the recorded proposal.")
        patch = patch | {"diff": diff}
        diagnosis = read_json(by_id[patch["details"]["diagnosis_artifact_id"]])
    decisions = []
    for record in artifacts:
        if record["kind"] == "repair_decision":
            decision = read_json(record)
            if decision is not None:
                decisions.append(decision)
    validations = [row for row in analysis["validations"] if patch and row["patch_id"] == patch["id"]]
    validation = validations[-1] if validations else {
        "status": "not_run", "full_suite_executed": False, "details": {},
        "error": "Aucune validation n’est enregistrée.",
    }
    limitations = ["La validation en copie conserve les permissions du compte qui exécute les tests."]
    limitations.extend(validation["details"].get("comparison", {}).get("limitations", []))
    warnings = list((diagnosis or {}).get("warnings", []))
    warnings.extend(
        f"{issue['path']} — {issue['message']}"
        for execution in executions for issue in execution.get("details", {}).get("report_issues", [])
    )
    warnings.extend(
        f"{item['filename']} ({item['id']}) — {item['status']}. {item['detail']}"
        for item in artifacts if item["status"] != "available"
    )
    if not executions:
        warnings.append("Aucune exécution n’est enregistrée pour cette analyse.")
    elif diagnosis is None and not analysis["diagnoses"]:
        warnings.append("Le rapport de diagnostic de l’exécution sélectionnée est indisponible.")
    options = analysis["options"]
    return {
        "schema_version": 1, "analysis_id": analysis_id, "project": analysis["project"],
        "analysis_status": analysis["status"], "execution_id": execution_id, "executions": executions,
        "diagnosis": diagnosis, "legacy_diagnoses": analysis["diagnoses"], "llm_calls": analysis["llm_calls"],
        "git": options.get("git"), "workspace": options.get("execution", {}).get("workspace"),
        "patch": patch, "decisions": decisions, "validation": validation, "validations": validations,
        "artifacts": artifacts, "warnings": warnings, "limitations": limitations,
    }


def _json(data: dict | list | None) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _block(body: str, language: str) -> str:
    fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", body)), default=0))
    content = body.rstrip("\n")
    return f"{fence}{language}\n{content}\n{fence}"


def render_markdown(report: dict) -> str:
    parts = [
        "# Rapport TestRepair AI",
        f"Analyse `{report['analysis_id']}`",
        f"Statut de l’analyse `{report['analysis_status']}`",
        "## Projet", _block(_json(report["project"]), "json"),
        "## Git et workspace", _block(_json({"git": report["git"], "workspace": report["workspace"]}), "json"),
        "## Exécutions", _block(_json(report["executions"]), "json"),
    ]
    patch = report["patch"]
    diagnostic_report = report["diagnosis"] or {}
    parts.extend(("## Diagnostic et preuves", _block(_json({
        "summary": diagnostic_report.get("summary"), "status": diagnostic_report.get("diagnostic_status"),
        "categories": diagnostic_report.get("business_categories"), "requirements": diagnostic_report.get("requirements"),
        "comparison": diagnostic_report.get("comparison"), "legacy_diagnoses": report["legacy_diagnoses"],
        "diagnostics": diagnostic_report.get("diagnostics", []),
        "advisor": diagnostic_report.get("advisor"), "llm_calls": report["llm_calls"],
    }), "json")))
    if patch:
        details = patch["details"]
        parts.extend((
            "## Proposition et garde-fous",
            f"Patch `{patch['id']}` de type `{patch['patch_type']}`",
            _block(details["explanation"], "text"),
            _block(patch["diff"], "diff") if patch["diff"] is not None else "Le diff enregistré est indisponible.",
            _block(_json({"generation": details.get("generation"), "guardrails": details["guardrails"],
                          "target": details["target"]}), "json"),
            "## Revue et application",
            f"Revue `{patch['review_status']}` · Application `{patch['application_status']}`",
            _block(_json({"files": patch["files"], "risk": details["risk"], "reviews": details.get("reviews", []),
                          "application": details.get("application")}), "json"),
        ))
    if report["decisions"]:
        parts.extend(("## Décisions sans proposition", _block(_json(report["decisions"]), "json")))
    validation = report["validation"]
    details = validation["details"]
    framework = "JUnit" if report["project"].get("language") == "java" else "pytest"
    parts.extend((f"## Validation {framework}", f"Statut `{validation['status']}`"))
    if framework == "JUnit" and "outcome" in details:
        parts.append(_block(_json({key: details[key] for key in ("outcome", "original_integrity")}), "json"))
    for title, name in (("Compilation", "compilation"), ("Test ciblé", "targeted"), ("Suite complète", "full")):
        if name in details:
            stage = details[name]
            parts.extend((f"### {title}", f"Statut `{stage['status']}`", _block(_json(stage), "json")))
    if details.get("comparison"):
        parts.extend(("### Avant et après", _block(_json(details["comparison"]), "json")))
    if validation["error"]:
        parts.append(_block(validation["error"], "text"))
    if report["artifacts"]:
        parts.extend(("## Artefacts", _block(_json(report["artifacts"]), "json")))
    if report["warnings"]:
        parts.extend(("## Avertissements", _block("\n".join(report["warnings"]), "text")))
    parts.extend(("## Limites", _block("\n".join(report["limitations"]), "text")))
    return "\n\n".join(parts) + "\n"


def _export_path(store: AnalysisStore, project: dict, path: Path) -> Path:
    destination = Path(os.path.abspath(path.expanduser()))
    if os.name == "nt":
        is_reserved = getattr(os.path, "isreserved", None)
        if str(destination).startswith(("\\\\?\\", "\\\\.\\")) or any(
            ":" in part or (is_reserved(part) if is_reserved else PureWindowsPath(part).is_reserved())
            for part in destination.parts[1:]
        ):
            raise ValueError("Use a regular Windows path for exports.")
    if destination.resolve() != destination or destination.is_relative_to(store.directory / "repairs"):
        raise ValueError("Choose an unlinked export location outside the retained repair copies.")
    original = Path(project["local_path"]).resolve()
    if destination.is_relative_to(original):
        raise ValueError("Export outside the original project.")
    if original.is_dir():
        git = GitAnalyzer().inspect(original, include_history=False)
        require_external_directory(destination, str(original), git, purpose="repair export")
    return destination


def _write_new(path: Path, content: str) -> None:
    workspace_identity(path.parent)
    if path.resolve() != path:
        raise ValueError("The export location changed or points through a link.")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def export_patch(store: AnalysisStore, patch_id: int, output: Path) -> Path:
    patch = RepairService(store).show(patch_id)
    project = store.get_analysis(patch["analysis_id"])["project"]
    destination = _export_path(store, project, output)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _write_new(destination, patch["diff"])
    return destination


def export_report(store: AnalysisStore, report: dict, output: Path) -> Path:
    destination = _export_path(store, report["project"], output)
    files = {
        "report.md": render_markdown(report), "report.json": _json(report),
        "diagnosis.json": _json(report["diagnosis"]), "validation.json": _json(report["validation"]),
    }
    if report["patch"] and report["patch"]["diff"] is not None:
        files["proposed-fix.diff"] = report["patch"]["diff"]
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    workspace_identity(destination)
    if any((destination / name).exists() or (destination / name).is_symlink() for name in files):
        raise ValueError("Choose an export directory without existing report files.")
    for name, content in files.items():
        _write_new(destination / name, content)
    return destination
