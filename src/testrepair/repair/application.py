"""Apply an explicitly reviewed diff to a dedicated, verified project copy."""

import os
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from testrepair.analysis.diagnostic_inputs import DiagnosticInputs, load_inputs
from testrepair.persistence import AnalysisStore
from testrepair.pipeline.patch_guard import PatchError
from testrepair.pipeline.workspace import ControlledWorkspace, workspace_fingerprint, workspace_identity
from testrepair.redaction import SecretRedactor

from .generator import Abstain, PatchTarget, editable_path, read_editable_file
from .guardrails import verify_patch


@dataclass(frozen=True)
class RepairPlan:
    analysis: dict
    execution: dict
    inputs: DiagnosticInputs
    target: PatchTarget


class RecheckFailed(PatchError):
    def __init__(self, checks: list[dict[str, str]]) -> None:
        super().__init__("The approved diff no longer passes the guardrails.")
        self.checks = checks


def load_plan(store: AnalysisStore, patch: dict) -> RepairPlan:
    details = patch["details"]
    target = PatchTarget.model_validate(details["target"])
    if (
        target.analysis_id != patch["analysis_id"] or target.patch_type != patch["patch_type"]
        or patch["files"] != [target.excerpt.file]
    ):
        raise ValueError("The proposal does not match its recorded scope.")
    analysis = store.get_analysis(patch["analysis_id"])
    execution = next((item for item in analysis["test_executions"] if item["id"] == target.execution_id), None)
    framework = "junit" if target.is_java else "pytest"
    if execution is None or execution["phase"] != "head" or execution["framework"] != framework:
        raise ValueError("The recorded head execution is unavailable.")
    saved = load_inputs(store, analysis, execution)
    if saved is None or saved.artifact_id != details["inputs_artifact_id"] or saved.data.snapshot_sha256 != target.snapshot_sha256:
        raise ValueError("The recorded diagnostic context is unavailable or has changed.")
    return RepairPlan(analysis, execution, saved.data, target)


def repair_directory(root: Path, patch_id: int, *, create: bool = False) -> Path:
    if type(patch_id) is not int or patch_id < 1:
        raise ValueError("Invalid patch identifier.")
    workspace_identity(root)
    parent = root / "repairs"
    if create:
        parent.mkdir(mode=0o700, exist_ok=True)
    workspace_identity(parent)
    directory = parent / str(patch_id)
    if create:
        directory.mkdir(mode=0o700)
    workspace_identity(directory)
    return directory


def applied_workspace(root: Path, patch: dict) -> Path:
    if (patch["review_status"], patch["application_status"]) != ("approved", "applied"):
        raise ValueError("Apply the approved patch before validation.")
    path = repair_directory(root, patch["id"]) / "workspace"
    application = patch["details"]["application"]
    if (
        list(workspace_identity(path)) != application["workspace_identity"]
        or workspace_fingerprint(path) != application["workspace_sha256"]
    ):
        raise ValueError("The applied workspace changed identity or content.")
    return path


def apply_exact(
    workspace: ControlledWorkspace, plan: RepairPlan, patch: dict, diff: str, redact: SecretRedactor,
) -> dict:
    target = plan.target
    details = patch["details"]
    identity = workspace.verify_identity()
    if workspace_fingerprint(workspace.path) != target.snapshot_sha256:
        raise Abstain("stale", "The project state changed since diagnosis. Generate a new proposal from a new execution.")
    filename = target.excerpt.file
    extension = ".java" if target.is_java else ".py"
    source = read_editable_file(workspace.path, filename, extension=extension)
    if source.original_sha256 != details["before_sha256"] or source.original_sha256 != target.excerpt.sha256:
        raise Abstain("stale", "The original file checksum changed.")
    guarded = verify_patch(target, source, diff, redact)
    if guarded.diff != diff or guarded.updated is None:
        raise RecheckFailed(guarded.checks)
    payload = source.encode(guarded.updated)
    if sha256(payload).hexdigest() != details["after_sha256"]:
        raise PatchError("The edit does not produce the approved content.")
    file = editable_path(workspace.path, filename, extension=extension)
    temporary = None
    try:
        with NamedTemporaryFile(dir=file.parent, prefix=".testrepair-edit-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, source.mode)
        workspace.verify_identity()
        if read_editable_file(workspace.path, filename, extension=extension).original_sha256 != source.original_sha256:
            raise Abstain("stale", "The file changed during application.")
        os.replace(temporary, editable_path(workspace.path, filename, extension=extension))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    workspace.verify_identity()
    if read_editable_file(workspace.path, filename, extension=extension).original_sha256 != details["after_sha256"]:
        raise PatchError("The workspace does not contain the exact approved edit.")
    return {
        "workspace_path": str(workspace.path), "workspace_identity": list(identity),
        "workspace_sha256": workspace_fingerprint(workspace.path),
        "applied_diff_artifact_id": patch["artifact_id"], "diff_sha256": details["diff_sha256"],
        "guardrails": guarded.checks,
    }
