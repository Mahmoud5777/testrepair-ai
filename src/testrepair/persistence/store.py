"""Write analysis history in SQLite and content in a managed directory."""

import os
import re
import shutil
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import case, func, inspect, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session, sessionmaker

from testrepair.ai.configuration import provider_redactor
from testrepair.redaction import SecretRedactor

from . import models
from .database import open_database, storage_directory

_ANALYSIS_ID = re.compile(r"[0-9a-f]{32}")
_FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}")
_ANALYSIS_UPDATES = {"status", "base_ref", "head_ref", "working_tree_status", "options", "summary", "error", "activity"}
_FINISHED = {"completed", "failed", "cancelled"}


class AnalysisNotFound(LookupError):
    """The requested analysis does not exist in this store."""

    def __init__(self) -> None:
        super().__init__("Analysis not found.")


class ArtifactReadError(ValueError):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class CaseRecord:
    name: str
    status: str
    duration_seconds: float | None = None
    classname: str | None = None
    error: str | None = None
    exception_type: str | None = None
    stack_trace: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _now() -> datetime:
    # SQLite's DATETIME stores wall time. All timestamps use UTC.
    return datetime.now(UTC).replace(tzinfo=None)


def _serialize(row: models.Base) -> dict[str, Any]:
    data = {}
    for column in inspect(row).mapper.column_attrs:
        value = getattr(row, column.key)
        data[column.key] = value.replace(tzinfo=UTC).isoformat() if isinstance(value, datetime) else value
    return data


def _analysis(session: Session, analysis_id: str) -> models.Analysis:
    if not _ANALYSIS_ID.fullmatch(analysis_id):
        raise AnalysisNotFound()
    analysis = session.get(models.Analysis, analysis_id)
    if analysis is None:
        raise AnalysisNotFound()
    return analysis


def _execution(
    session: Session, analysis_id: str, execution_id: int, *, phase: str | None = None,
) -> models.TestExecution:
    execution = session.get(models.TestExecution, execution_id)
    if execution is None or execution.analysis_id != analysis_id or (phase and execution.phase != phase):
        raise ValueError("Execution does not match the analysis or the required phase.")
    return execution


class AnalysisStore:
    def __init__(self, directory: Path | str | None = None, *, redact: SecretRedactor | None = None) -> None:
        self.directory = storage_directory(directory)
        self._artifact_root = self.directory / "artifacts"
        self._redact = redact if redact is not None else provider_redactor()
        self._engine = open_database(self.directory)
        self._sessions = sessionmaker(bind=self._engine)

    def __enter__(self) -> "AnalysisStore":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._engine.dispose()

    def set_redactor(self, redact: SecretRedactor) -> None:
        """Refresh the secret set after a local configuration update."""
        self._redact = redact

    def known_project_paths(self) -> list[Path]:
        with self._sessions() as session:
            return [Path(value) for value in session.scalars(select(models.Project.local_path))]

    def create_analysis(
        self, project_path: Path | str, *, name: str | None = None,
        origin: str = "external", status: str = "pending", language: str | None = None,
        framework: str | None = None, build_tool: str | None = None,
        base_ref: str | None = None, head_ref: str | None = None,
        working_tree_status: str | None = None, options: dict | None = None, activity: dict | None = None,
    ) -> str:
        if status not in models.ANALYSIS_STATES or origin not in models.ANALYSIS_ORIGINS:
            raise ValueError("Invalid analysis status or origin.")
        now = _now()
        analysis_id = uuid4().hex
        path = Path(project_path).expanduser().resolve()
        path_key = sha256(os.fsencode(os.path.normcase(path))).hexdigest()
        project_data = self._redact.value({
            "name": name or path.name or str(path),
            "local_path": str(path),
            "language": language,
            "framework": framework,
            "build_tool": build_tool,
        })
        project = insert(models.Project).values(
            **project_data, path_key=path_key, first_detected_at=now, last_analyzed_at=now,
        )
        project = project.on_conflict_do_update(
            index_elements=[models.Project.path_key],
            set_={**{key: value for key, value in project_data.items() if value is not None}, "last_analyzed_at": now},
        )
        with self._sessions.begin() as session:
            session.execute(project)
            project_id = session.scalar(select(models.Project.id).where(models.Project.path_key == path_key))
            session.add(models.Analysis(
                id=analysis_id, project_id=project_id, origin=origin, status=status,
                base_ref=self._redact.optional(base_ref), head_ref=self._redact.optional(head_ref),
                working_tree_status=self._redact.optional(working_tree_status),
                options=self._redact.value(options or {}), activity=self._redact.value(activity),
                created_at=now, updated_at=now,
                started_at=None if status == "pending" else now,
                finished_at=now if status in _FINISHED else None,
            ))
        return analysis_id

    def update_analysis(self, analysis_id: str, **changes: Any) -> None:
        if changes.keys() - _ANALYSIS_UPDATES:
            raise ValueError("Unsupported analysis fields.")
        if "status" in changes and changes["status"] not in models.ANALYSIS_STATES:
            raise ValueError("Invalid analysis status.")
        if "options" in changes and not isinstance(changes["options"], dict):
            raise ValueError("Analysis options must be an object.")
        with self._sessions.begin() as session:
            row = _analysis(session, analysis_id)
            now = _now()
            for key, value in changes.items():
                setattr(row, key, value if key == "status" else self._redact.value(value))
            row.updated_at = now
            if "status" in changes:
                if row.started_at is None and row.status != "pending":
                    row.started_at = now
                row.finished_at = (row.finished_at or now) if row.status in _FINISHED else None

    def analysis_status(self, analysis_id: str) -> dict[str, Any]:
        with self._sessions() as session:
            row = _analysis(session, analysis_id)
            values = _serialize(row)
            return {key: values[key] for key in
                    ("id", "status", "activity", "summary", "error", "created_at", "updated_at", "finished_at")}

    def recover_activity(self) -> None:
        """Finish previously active API records when the next server owns this storage."""
        with self._sessions.begin() as session:
            active = models.Analysis.activity["state"].as_string().in_(("queued", "running", "cancelling"))
            now = _now()
            for row in session.scalars(select(models.Analysis).where(active)):
                message = "The local server stopped during this operation."
                row.activity = row.activity | {"state": "interrupted", "error": message}
                row.updated_at = now
                if row.status in ("pending", "running"):
                    row.status, row.finished_at, row.error = "failed", now, message
                session.execute(update(models.Patch).where(
                    models.Patch.analysis_id == row.id, models.Patch.application_status == "applying",
                ).values(application_status="failed"))

    def projects(self, *, limit: int = 20, offset: int = 0, project_id: int | None = None) -> dict[str, Any]:
        project, analysis = models.Project, models.Analysis
        recent = select(analysis.id).where(analysis.project_id == project.id).order_by(
            analysis.created_at.desc(), analysis.id.desc(),
        ).limit(1).correlate(project).scalar_subquery()
        stmt = select(project, analysis.id, analysis.head_ref).outerjoin(analysis, analysis.id == recent)
        count = select(func.count(project.id))
        if project_id is not None:
            stmt, count = stmt.where(project.id == project_id), count.where(project.id == project_id)
        stmt = stmt.order_by(project.last_analyzed_at.desc(), project.id.desc()).offset(offset).limit(limit)
        with self._sessions() as session:
            items = [
                _serialize(row) | {"last_analysis_id": last_id, "last_commit": head}
                for row, last_id, head in session.execute(stmt)
            ]
            return {"items": items, "total": session.scalar(count), "limit": limit, "offset": offset}

    def history(self, **filters) -> list[dict[str, Any]]:
        return self.history_page(**filters)["items"]

    def history_page(
        self, *, limit: int | None = None, offset: int = 0, project: str | None = None,
        status: str | None = None, origin: str | None = None, order: str = "newest",
        project_id: int | None = None, language: str | None = None, category: str | None = None,
        since: datetime | None = None, until: datetime | None = None, execution_status: str | None = None,
    ) -> dict[str, Any]:
        if (limit is not None and limit < 1) or offset < 0:
            raise ValueError("Use a positive history limit and a nonnegative offset.")
        if (status is not None and status not in models.ANALYSIS_STATES) or (
            origin is not None and origin not in models.ANALYSIS_ORIGINS
        ) or order not in {"oldest", "newest"}:
            raise ValueError("Invalid history filter or order.")
        count = (
            select(func.coalesce(func.sum(models.FailureReport.diagnostic_count), 0))
            .where(models.FailureReport.analysis_id == models.Analysis.id).scalar_subquery()
        )
        statement = select(models.Analysis, models.Project, count).join(models.Project)
        if project:
            statement = statement.where(or_(models.Project.name.icontains(project, autoescape=True),
                                            models.Project.local_path.icontains(project, autoescape=True),
                                            models.Analysis.id.icontains(project, autoescape=True)))
        if project_id is not None:
            statement = statement.where(models.Project.id == project_id)
        if language is not None:
            statement = statement.where(models.Project.language == language)
        if since is not None:
            statement = statement.where(models.Analysis.created_at >= since)
        if until is not None:
            statement = statement.where(models.Analysis.created_at < until)
        if category is not None:
            report = models.FailureReport
            structured = select(report.execution_id).where(
                report.analysis_id == models.Analysis.id, report.report["business_categories"][category].as_integer() > 0,
            ).exists()
            legacy = select(models.Diagnosis.id).where(
                models.Diagnosis.analysis_id == models.Analysis.id, models.Diagnosis.category == category,
            ).exists()
            statement = statement.where(or_(structured, legacy))
        if execution_status is not None:
            execution = models.TestExecution
            last_status = select(execution.status).where(execution.analysis_id == models.Analysis.id).order_by(
                (execution.phase == "head").desc(), execution.id.desc(),
            ).limit(1).scalar_subquery()
            statement = statement.where(last_status == execution_status)
        if status is not None:
            statement = statement.where(models.Analysis.status == status)
        if origin is not None:
            statement = statement.where(models.Analysis.origin == origin)
        total_select = select(func.count()).select_from(statement.with_only_columns(
            models.Analysis.id, maintain_column_froms=True,
        ).subquery())
        fields = (models.Analysis.created_at, models.Analysis.id)
        statement = statement.order_by(*(field.desc() if order == "newest" else field.asc() for field in fields))
        if offset:
            statement = statement.offset(offset)
        if limit is not None:
            statement = statement.limit(limit)
        with self._sessions() as session:
            session.connection().exec_driver_sql("BEGIN")
            rows = {
                analysis.id: _serialize(analysis) | {
                    "project": _serialize(item), "failure_diagnostic_count": total,
                    "execution_status": None, "diagnosis_categories": [], "diagnostic_status": None,
                    "patch_status": None, "validation_status": None,
                }
                for analysis, item, total in session.execute(statement)
            }
            ids = list(rows)
            for start in range(0, len(ids), 400):
                self._history_page_details(session, rows, ids[start:start + 400])
            return {"items": list(rows.values()), "total": session.scalar(total_select),
                    "limit": limit, "offset": offset}

    def dashboard(self) -> dict[str, Any]:
        analysis, execution, report = models.Analysis, models.TestExecution, models.FailureReport
        activity = analysis.activity["state"].as_string()
        status = case(
            (activity == "queued", "pending"), (activity.in_(("running", "cancelling")), "running"),
            else_=analysis.status,
        )
        patch, validation, call = models.Patch, models.Validation, models.LLMCall
        with self._sessions() as session:
            statuses = dict(session.execute(select(status, func.count()).group_by(status)).all())
            categories = {
                name: session.scalar(select(func.coalesce(func.sum(
                    report.report["business_categories"][name].as_integer(),
                ), 0))) for name in models.DIAGNOSES
            }
            no_report = ~select(report.execution_id).where(report.analysis_id == models.Diagnosis.analysis_id).exists()
            for name, number in session.execute(select(
                models.Diagnosis.category, func.count(),
            ).where(no_report).group_by(models.Diagnosis.category)):
                categories[name] = categories.get(name, 0) + number
            proposed = session.scalar(select(func.count(patch.id)))
            validated = session.scalar(select(func.count(func.distinct(validation.patch_id))).where(validation.status == "passed"))
            duration = session.scalar(select(func.avg(execution.duration_seconds)).where(execution.phase == "head"))
            provider_rows = session.execute(select(
                call.provider, func.count(), func.sum(case(
                    (call.status.in_(("accepted", "partial", "success", "ok")), 0), else_=1,
                )),
            ).group_by(call.provider).order_by(call.provider)).all()
        return {
            "total_analyses": sum(statuses.values()), "statuses": {k: statuses.get(k, 0) for k in models.ANALYSIS_STATES},
            "diagnoses": categories, "proposed_patches": proposed, "validated_patches": validated,
            "repair_success_rate": validated / proposed if proposed else None, "average_execution_seconds": duration,
            "providers": [{"provider": name, "calls": n, "errors": errors} for name, n, errors in provider_rows],
            "recent_analyses": self.history(limit=6), "recent_projects": self.projects(limit=5)["items"],
        }

    @staticmethod
    def _history_page_details(session: Session, rows: dict, ids: list[str]) -> None:
        execution, report, patch, validation = models.TestExecution, models.FailureReport, models.Patch, models.Validation
        executions = select(execution.analysis_id, execution.status).where(execution.analysis_id.in_(ids)).order_by(
            (execution.phase == "head").desc(), execution.id.desc(),
        )
        for analysis_id, status in session.execute(executions):
            if rows[analysis_id]["execution_status"] is None:
                rows[analysis_id]["execution_status"] = status
        reports = select(
            report.analysis_id, report.report["business_categories"], report.report["diagnostic_status"],
        ).where(report.analysis_id.in_(ids)).order_by(report.execution_id.desc())
        diagnosed = set()
        for analysis_id, categories, status in session.execute(reports):
            if analysis_id not in diagnosed:
                diagnosed.add(analysis_id)
                rows[analysis_id]["diagnosis_categories"] = sorted(categories) if isinstance(categories, dict) else []
                rows[analysis_id]["diagnostic_status"] = status
        legacy = select(models.Diagnosis.analysis_id, models.Diagnosis.category).where(
            models.Diagnosis.analysis_id.in_(ids),
        ).distinct().order_by(models.Diagnosis.category)
        for analysis_id, category in session.execute(legacy):
            if analysis_id not in diagnosed:
                rows[analysis_id]["diagnosis_categories"].append(category)
        selected = {}
        patches = select(patch.analysis_id, patch.id, patch.review_status, patch.application_status).where(
            patch.analysis_id.in_(ids),
        ).order_by(patch.id.desc())
        for analysis_id, patch_id, review, application in session.execute(patches):
            if rows[analysis_id]["patch_status"] is None:
                rows[analysis_id]["patch_status"] = {"id": patch_id, "review": review, "application": application}
                selected[patch_id] = analysis_id
        if selected:
            outcomes = select(validation.patch_id, validation.status).where(
                validation.patch_id.in_(selected),
            ).order_by(validation.id.desc())
            for patch_id, status in session.execute(outcomes):
                row = rows[selected[patch_id]]
                if row["validation_status"] is None:
                    row["validation_status"] = status

    def get_analysis(self, analysis_id: str) -> dict[str, Any]:
        with self._sessions() as session:
            # Keep all related queries on the same SQLite read snapshot.
            session.connection().exec_driver_sql("BEGIN")
            row = _analysis(session, analysis_id)
            data = _serialize(row)
            data["project"] = _serialize(session.get(models.Project, row.project_id))
            for key, model in (
                ("test_executions", models.TestExecution), ("diagnoses", models.Diagnosis),
                ("llm_calls", models.LLMCall), ("patches", models.Patch), ("artifacts", models.Artifact),
            ):
                related = select(model).where(model.analysis_id == analysis_id).order_by(model.created_at, model.id)
                data[key] = [_serialize(item) for item in session.scalars(related)]
            cases_by_execution = defaultdict(list)
            cases = (
                select(models.TestCaseResult).join(models.TestExecution)
                .where(models.TestExecution.analysis_id == analysis_id).order_by(models.TestCaseResult.id)
            )
            for case in session.scalars(cases):
                cases_by_execution[case.execution_id].append(_serialize(case))
            for execution in data["test_executions"]:
                execution["test_cases"] = cases_by_execution[execution["id"]]
            validations = (
                select(models.Validation).join(models.Patch)
                .where(models.Patch.analysis_id == analysis_id).order_by(models.Validation.id)
            )
            data["validations"] = [_serialize(item) for item in session.scalars(validations)]
            reports = select(models.FailureReport.report).where(
                models.FailureReport.analysis_id == analysis_id,
            ).order_by(models.FailureReport.execution_id)
            data["failure_reports"] = list(session.scalars(reports))
            return data

    def record_failure_report(self, analysis_id: str, execution_id: int, report: dict) -> dict:
        stored = self._redact.value(report)
        values = {
            "report": stored, "diagnostic_count": len(stored["diagnostics"]), "created_at": _now(),
        }
        with self._sessions.begin() as session:
            _analysis(session, analysis_id)
            _execution(session, analysis_id, execution_id)
            statement = insert(models.FailureReport).values(
                analysis_id=analysis_id, execution_id=execution_id, **values,
            )
            session.execute(statement.on_conflict_do_update(
                index_elements=[models.FailureReport.execution_id], set_=values,
            ))
        return stored

    def diagnostic_counts(self, analysis_ids: Sequence[str]) -> dict[str, int]:
        if not analysis_ids:
            return {}
        with self._sessions() as session:
            rows = session.execute(
                select(models.FailureReport.analysis_id, func.sum(models.FailureReport.diagnostic_count))
                .where(models.FailureReport.analysis_id.in_(analysis_ids))
                .group_by(models.FailureReport.analysis_id)
            )
            return {analysis_id: count for analysis_id, count in rows}

    def _artifact_directory(self, analysis_id: str) -> Path:
        directory = self._artifact_root / analysis_id
        if directory.resolve() != directory:
            raise ValueError("The analysis artifact directory must be inside the storage directory.")
        return directory

    def delete_analysis(self, analysis_id: str) -> bool:
        if not _ANALYSIS_ID.fullmatch(analysis_id):
            return False
        self._artifact_directory(analysis_id)
        with self._sessions.begin() as session:
            row = session.get(models.Analysis, analysis_id)
            if row is not None:
                session.delete(row)
        # Once the rows are gone, the same id can be used to retry file cleanup.
        # A process that records an artifact locks the database before writing it.
        try:
            shutil.rmtree(self._artifact_directory(analysis_id))
        except FileNotFoundError:
            pass
        return row is not None

    def record_execution(
        self, analysis_id: str, *, phase: str, framework: str, status: str,
        cases: Iterable[CaseRecord] = (), command: Sequence[str] = (),
        exit_code: int | None = None, duration_seconds: float | None = None,
        error: str | None = None, attempt: int = 1, details: dict | None = None,
    ) -> int:
        if phase not in models.EXECUTION_PHASES or status not in models.EXECUTION_STATES:
            raise ValueError("Invalid test execution phase or status.")
        with self._sessions.begin() as session:
            _analysis(session, analysis_id)
            execution = models.TestExecution(
                analysis_id=analysis_id, phase=phase, framework=self._redact.text(framework),
                status=status, command=self._redact.value(list(command)), exit_code=exit_code,
                duration_seconds=duration_seconds, error=self._redact.optional(error),
                attempt=attempt, created_at=_now(), details=self._redact.value(details or {}),
            )
            session.add(execution)
            session.flush()
            execution_id = execution.id
            for case in cases:
                if case.status not in models.CASE_STATES or not case.name:
                    raise ValueError("Invalid test case name or status.")
                data = self._redact.value(asdict(case))
                data["status"] = case.status
                session.add(models.TestCaseResult(execution_id=execution_id, **data))
        return execution_id

    def record_diagnosis(
        self, analysis_id: str, *, category: str, summary: str,
        evidence: Sequence[dict] = (), missing_information: Sequence[str] = (),
        explanation: str | None = None, confidence: float | None = None, method: str = "llm",
        provider: str | None = None, model: str | None = None, attempt: int = 1,
    ) -> int:
        if category not in models.DIAGNOSES:
            raise ValueError("Invalid diagnosis category.")
        values = self._redact.value({
            "summary": summary, "evidence": list(evidence), "missing_information": list(missing_information),
            "explanation": explanation, "method": method, "provider": provider, "model": model,
        })
        return self._record(models.Diagnosis(
            analysis_id=analysis_id, category=category, confidence=confidence,
            attempt=attempt, created_at=_now(), **values,
        ))

    def record_llm_call(
        self, analysis_id: str, *, task: str, provider: str, model: str, status: str,
        attempt: int = 1, duration_seconds: float | None = None,
        input_tokens: int | None = None, output_tokens: int | None = None,
        cost: float | None = None, error: str | None = None, details: dict | None = None,
    ) -> int:
        values = self._redact.value({
            "task": task, "provider": provider, "model": model, "status": status,
            "error": error, "details": details or {},
        })
        return self._record(models.LLMCall(
            analysis_id=analysis_id, attempt=attempt, duration_seconds=duration_seconds,
            input_tokens=input_tokens, output_tokens=output_tokens, cost=cost, created_at=_now(), **values,
        ))

    def _record(self, row: models.Diagnosis | models.LLMCall) -> int:
        with self._sessions.begin() as session:
            _analysis(session, row.analysis_id)
            session.add(row)
            session.flush()
            return row.id

    def add_artifact(
        self, analysis_id: str, *, filename: str, content: str, kind: str,
        media_type: str = "text/plain", execution_id: int | None = None,
    ) -> str:
        if not _FILENAME.fullmatch(filename) or self._redact.text(filename) != filename or filename.endswith("."):
            raise ValueError("Invalid artifact filename.")
        blob = self._redact.text(content).encode("utf-8")
        artifact_id = uuid4().hex
        target = None
        created = False
        try:
            with self._sessions.begin() as session:
                _analysis(session, analysis_id)
                if execution_id is not None:
                    _execution(session, analysis_id, execution_id)
                directory = self._artifact_directory(analysis_id)
                target = directory / f"{artifact_id}-{filename}"
                session.add(models.Artifact(
                    id=artifact_id, analysis_id=analysis_id, execution_id=execution_id, filename=filename,
                    relative_path=target.relative_to(self.directory).as_posix(), kind=self._redact.text(kind),
                    media_type=self._redact.text(media_type), size_bytes=len(blob),
                    sha256=sha256(blob).hexdigest(), created_at=_now(),
                ))
                session.flush()
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open("xb") as file:
                    created = True
                    file.write(blob)
        except BaseException:
            if created and target is not None:
                target.unlink(missing_ok=True)
            raise
        return artifact_id

    def read_artifact(self, analysis_id: str, artifact_id: str, *, max_bytes: int) -> bytes:
        with self._sessions() as session:
            _analysis(session, analysis_id)
            artifact = session.get(models.Artifact, artifact_id)
            if artifact is None or artifact.analysis_id != analysis_id:
                raise ValueError("Artifact does not belong to the analysis.")
            path = self.directory / artifact.relative_path
            directory = self._artifact_directory(analysis_id)
            if path.parent != directory or path.resolve() != path:
                raise ArtifactReadError("unsafe", "Artifact is outside the analysis directory or linked.")
            if not path.is_file():
                raise ArtifactReadError("missing", "Artifact is unavailable or is not a regular file.")
            if artifact.size_bytes > max_bytes:
                raise ArtifactReadError("unverified_size", "Artifact exceeds the read size limit.")
            try:
                with path.open("rb") as stream:
                    data = stream.read(max_bytes + 1)
            except FileNotFoundError:
                raise ArtifactReadError("missing", "Artifact is unavailable.") from None
            if len(data) != artifact.size_bytes or sha256(data).hexdigest() != artifact.sha256:
                raise ArtifactReadError("corrupt", "Artifact integrity check failed.")
            return data

    def record_patch(
        self, analysis_id: str, *, artifact_id: str, patch_type: str, files: Sequence[str] = (),
        review_status: str = "pending", application_status: str = "proposed", attempt: int = 1,
        details: dict | None = None,
    ) -> int:
        if patch_type not in models.PATCH_TYPES:
            raise ValueError("Invalid patch type.")
        with self._sessions.begin() as session:
            _analysis(session, analysis_id)
            artifact = session.get(models.Artifact, artifact_id)
            if artifact is None or artifact.analysis_id != analysis_id or artifact.kind != "patch":
                raise ValueError("Patch artifact does not belong to the analysis.")
            patch = models.Patch(
                analysis_id=analysis_id, artifact_id=artifact_id, patch_type=patch_type,
                files=self._redact.value(list(files)), review_status=self._redact.text(review_status),
                application_status=self._redact.text(application_status), attempt=attempt, created_at=_now(),
                details=self._redact.value(details or {}),
            )
            session.add(patch)
            session.flush()
            return patch.id

    def get_patch(self, patch_id: int) -> dict[str, Any]:
        with self._sessions() as session:
            row = session.get(models.Patch, patch_id)
            if row is None:
                raise ValueError("Patch not found.")
            return _serialize(row)

    def transition_patch(
        self, patch_id: int, *, before: tuple[str, str], after: tuple[str, str], metadata: dict,
    ) -> dict[str, Any]:
        """Update a repair in a single compare-and-set transaction."""
        with self._sessions.begin() as session:
            patch = session.get(models.Patch, patch_id)
            if patch is None or patch.details.get("workflow_version") != 1:
                raise ValueError("No external Python repair with this identifier.")
            statement = update(models.Patch).where(
                models.Patch.id == patch_id, models.Patch.review_status == before[0],
                models.Patch.application_status == before[1],
            ).values(
                review_status=after[0], application_status=after[1],
                details=patch.details | self._redact.value(metadata),
            )
            if session.execute(statement).rowcount != 1:
                raise ValueError("The patch state changed. Reload it and retry the appropriate action.")
            session.refresh(patch)
            return _serialize(patch)

    def record_validation(
        self, analysis_id: str, *, patch_id: int, status: str, execution_id: int | None = None,
        targeted_tests: Sequence[str] = (), full_suite_executed: bool = False,
        regressions: Sequence[str] = (), error: str | None = None,
        details: dict | None = None,
    ) -> int:
        with self._sessions.begin() as session:
            _analysis(session, analysis_id)
            patch = session.get(models.Patch, patch_id)
            if patch is None or patch.analysis_id != analysis_id:
                raise ValueError("Patch does not belong to the analysis.")
            if execution_id is not None:
                _execution(session, analysis_id, execution_id, phase="validation")
            validation = models.Validation(
                patch_id=patch_id, execution_id=execution_id, status=self._redact.text(status),
                targeted_tests=self._redact.value(list(targeted_tests)), full_suite_executed=full_suite_executed,
                regressions=self._redact.value(list(regressions)), error=self._redact.optional(error), created_at=_now(),
                details=self._redact.value(details or {}),
            )
            session.add(validation)
            session.flush()
            return validation.id
