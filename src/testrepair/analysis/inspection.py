"""Prepare an external project analysis and record what was observed."""

from dataclasses import asdict
from pathlib import Path

from testrepair.persistence import AnalysisStore
from testrepair.persistence.database import storage_directory
from testrepair.redaction import SecretRedactor

from .git_analyzer import GitAnalyzer, GitInspection
from .project_detector import ProjectInfo


def require_external_directory(directory: Path, project_path: str, git: GitInspection, *, purpose: str) -> None:
    protected = [project_path, *git.metadata_directories]
    if git.repository_root:
        protected.append(git.repository_root)
    if any(directory.is_relative_to(Path(path)) for path in protected):
        raise ValueError(f"Choose a {purpose} directory outside the inspected project and its Git repository.")


def inspect_project(
    project: ProjectInfo, *, base: str | None = None, head: str | None = None,
    directory: Path | None = None,
) -> tuple[dict, int]:
    git = GitAnalyzer().inspect(project.path, base=base, head=head)
    redact = SecretRedactor()
    detected = redact.value(asdict(project))
    git_data = redact.value(asdict(git))
    payload = {"project": detected, "git": git_data, "analysis_id": None}
    if git.comparison.status == "invalid_reference":
        return payload, 1
    if project.language not in {"python", "java"}:
        return payload, 0

    storage = storage_directory(directory)
    require_external_directory(storage, project.path, git, purpose="storage")

    with AnalysisStore(storage) as store:
        payload["analysis_id"] = store.create_analysis(
            project.path, name=project.name, language=project.language, framework=project.test_framework,
            build_tool=project.dependency_manager, base_ref=git.comparison.base_ref,
            head_ref=git.comparison.head_ref or git.current_commit,
            working_tree_status=git.working_tree_status,
            options={"operation": "inspect", "inspection_version": 1, "project": detected, "git": git_data},
        )
    return payload, 0
