"""Orchestrate proposals and persist explicit review decisions."""

import json
from datetime import UTC, datetime
from getpass import getuser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from testrepair.ai.provider import AIProvider
from testrepair.analysis.diagnostic_inputs import load_inputs
from testrepair.analysis.git_analyzer import GitAnalyzer
from testrepair.analysis.inspection import require_external_directory
from testrepair.analysis.project_detector import project_directory
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.external_runner import execution_redactor
from testrepair.pipeline.patch_guard import MAX_PATCH_BYTES, PatchError
from testrepair.pipeline.workspace import ControlledWorkspace, workspace_fingerprint

from .application import RecheckFailed, apply_exact, load_plan, repair_directory
from .generator import Abstain, diagnose_selection, propose, read_editable_file, target_from_diagnosis
from .guardrails import verify_patch
from .validation import validate_patch


def _when() -> str:
    return datetime.now(UTC).isoformat()


def _json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def repair_original(analysis: dict, storage: Path) -> Path:
    original = project_directory(analysis["project"]["local_path"])
    if Path(analysis["project"]["local_path"]) != original:
        raise ValueError("The original project path changed identity or points through a link.")
    git = GitAnalyzer().inspect(original, include_history=False)
    require_external_directory(storage, str(original), git, purpose="repair storage")
    return original


class RepairService:
    def __init__(self, store: AnalysisStore, *, provider: AIProvider | None = None) -> None:
        self.store = store
        self.provider = provider
        self.redact = execution_redactor()

    def _decision(
        self, report: dict, diagnosis: dict | None, *, status: str, code: str, reason: str, checks: list | None = None,
    ) -> dict:
        data = self.redact.value({
            "analysis_id": report["analysis_id"], "execution_id": report["execution"]["id"],
            "diagnosis_id": diagnosis["diagnostic_id"] if diagnosis else None,
            "status": status, "reason_code": code, "reason": reason, "guardrails": checks or [],
            "created_at": _when(),
        })
        artifact = self.store.add_artifact(
            report["analysis_id"], filename="repair-decision.json", kind="repair_decision",
            media_type="application/json", execution_id=report["execution"]["id"], content=_json(data),
        )
        return data | {"artifact_id": artifact}

    def generate(self, analysis_id: str, *, diagnosis_id: str | None = None) -> dict:
        analysis = self.store.get_analysis(analysis_id)
        report, diagnosis = diagnose_selection(analysis, diagnosis_id)
        execution, = [item for item in analysis["test_executions"] if item["id"] == report["execution"]["id"]]
        inputs = load_inputs(self.store, analysis, execution)
        try:
            target = target_from_diagnosis(analysis, execution, report, diagnosis, inputs)
            original = repair_original(analysis, self.store.directory)
            with TemporaryDirectory(prefix="proposal-", dir=self.store.directory) as temporary:
                with ControlledWorkspace(
                    original, Path(temporary).resolve() / "workspace",
                    patterns=tuple(inputs.data.exclude_patterns), default_excludes=inputs.data.default_excludes,
                ) as workspace:
                    if workspace_fingerprint(workspace.path) != target.snapshot_sha256:
                        raise Abstain("stale", "L’état du projet a changé depuis le diagnostic. Relancer les tests en copie.")
                    source = read_editable_file(workspace.path, target.excerpt.file,
                                                extension=".java" if target.is_java else ".py")
                    candidate = propose(target, source, self.redact, self.provider)
                    guarded = verify_patch(target, source, candidate.diff, self.redact)
        except Abstain as exc:
            return self._decision(report, diagnosis, status="abstained", code=exc.code, reason=str(exc))
        except (OSError, PatchError, ValueError) as exc:
            return self._decision(report, diagnosis, status="rejected", code="workspace_or_path",
                                  reason=str(exc), checks=[{"code": "workspace_and_path", "status": "rejected", "detail": str(exc)}])
        if guarded.diff is None:
            return self._decision(report, diagnosis, status="rejected", code="guardrail", checks=guarded.checks,
                                  reason="La proposition a été bloquée par les garde-fous.")
        snapshot = self.store.add_artifact(
            analysis_id, filename="diagnosis.json", kind="repair_diagnosis", media_type="application/json",
            execution_id=execution["id"], content=_json(report),
        )
        diff = self.store.add_artifact(
            analysis_id, filename="proposed-fix.diff", kind="patch", media_type="text/x-diff",
            execution_id=execution["id"], content=guarded.diff,
        )
        patch = self.store.record_patch(
            analysis_id, artifact_id=diff, patch_type=target.patch_type, files=[target.excerpt.file],
            review_status="pending_review", details={
                "workflow_version": 1, "target": target.model_dump(mode="json"),
                "diagnosis_artifact_id": snapshot, "inputs_artifact_id": inputs.artifact_id,
                "before_sha256": source.original_sha256, "after_sha256": sha256(source.encode(guarded.updated)).hexdigest(),
                "diff_sha256": sha256(guarded.diff.encode("utf-8")).hexdigest(),
                "explanation": candidate.explanation, "guardrails": guarded.checks,
                "generation": candidate.generation, "risk": (
                    "manual_review" if any(item["status"] == "manual_review" for item in guarded.checks) else "bounded"
                ),
            },
        )
        return self.show(patch)

    def patch(self, patch_id: int) -> dict:
        patch = self.store.get_patch(patch_id)
        if patch["details"].get("workflow_version") != 1:
            raise ValueError("This record is not a reviewable external Python proposal.")
        return patch

    def diff(self, patch: dict) -> str:
        blob = self.store.read_artifact(patch["analysis_id"], patch["artifact_id"], max_bytes=MAX_PATCH_BYTES)
        if sha256(blob).hexdigest() != patch["details"]["diff_sha256"]:
            raise ValueError("The proposed diff does not match the recorded checksum.")
        return blob.decode("utf-8")

    def show(self, patch_id: int) -> dict:
        patch = self.patch(patch_id)
        return patch | {"diff": self.diff(patch)}

    def review(self, patch_id: int, *, approve: bool, note: str | None = None) -> dict:
        patch = self.patch(patch_id)
        prior = patch["review_status"], patch["application_status"]
        allowed = {"pending_review"} if approve else {"pending_review", "approved"}
        if prior[0] not in allowed or prior[1] != "proposed":
            raise ValueError("This patch cannot be approved or rejected in its current state.")
        if approve:
            self.diff(patch)
        decision = "approved" if approve else "rejected"
        event = {"decision": decision, "at": _when(), "by": getuser(), "note": (note or "")[:1000],
                 "diff_sha256": patch["details"]["diff_sha256"]}
        history = [*patch["details"].get("reviews", []), event]
        return self.store.transition_patch(patch_id, before=prior, after=(decision, "proposed"),
                                           metadata={"review": event, "reviews": history})

    def apply(self, patch_id: int) -> dict:
        patch = self.patch(patch_id)
        approval = patch["details"].get("review") or {}
        if (
            (patch["review_status"], patch["application_status"]) != ("approved", "proposed")
            or approval.get("decision") != "approved" or approval.get("diff_sha256") != patch["details"]["diff_sha256"]
        ):
            raise ValueError("Apply requires an explicit approval of this exact proposed diff.")
        self.store.transition_patch(patch_id, before=("approved", "proposed"), after=("approved", "applying"),
                                    metadata={"application_started_at": _when()})
        try:
            diff = self.diff(patch)
            plan = load_plan(self.store, patch)
            original = repair_original(plan.analysis, self.store.directory)
            directory = repair_directory(self.store.directory, patch_id, create=True)
            with ControlledWorkspace(
                original, directory / "workspace", patterns=tuple(plan.inputs.exclude_patterns),
                default_excludes=plan.inputs.default_excludes,
            ) as workspace:
                applied = apply_exact(workspace, plan, patch, diff, self.redact) | {"at": _when()}
                result = self.store.transition_patch(
                    patch_id, before=("approved", "applying"), after=("approved", "applied"),
                    metadata={"application": applied},
                )
                workspace.keep = True
                return result
        except (OSError, ValueError, RuntimeError, KeyboardInterrupt) as exc:
            status = exc.code if isinstance(exc, Abstain) else "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed"
            application = {"at": _when(), "error": self.redact.text(str(exc))}
            if isinstance(exc, RecheckFailed):
                application["guardrails"] = exc.checks
            self.store.transition_patch(
                patch_id, before=("approved", "applying"), after=("approved", status),
                metadata={"application": application},
            )
            raise

    def validate(self, patch_id: int, *, trust_project: bool, timeout: float = 90) -> dict:
        return validate_patch(self.store, self.patch(patch_id), timeout=timeout, trust_project=trust_project)
