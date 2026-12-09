"""The local API uses the same execution, diagnosis, and review services as the CLI."""

import json
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from testrepair.ai.configuration import ACTIVE_PROVIDER, DEFAULT_MODELS, ProviderConfiguration, save_provider_settings
from testrepair.ai.free_providers import GroqProvider
from testrepair.ai.provider import ProviderError
from testrepair.analysis.diagnostic_service import DiagnosticService
from testrepair.analysis.git_analyzer import GitAnalyzer
from testrepair.analysis.inspection import require_external_directory
from testrepair.analysis.project_detector import ProjectDetector
from testrepair.application import run_analysis
from testrepair.doctor import doctor
from testrepair.local_config import checked_file, config_directory, load_runtime_settings, save_runtime_settings
from testrepair.persistence import AnalysisStore
from testrepair.persistence.database import storage_directory
from testrepair.persistence.store import AnalysisNotFound, ArtifactReadError
from testrepair.pipeline.external_runner import execution_redactor
from testrepair.repair.reporting import render_markdown, repair_report
from testrepair.repair.service import RepairService

from . import schemas as s
from .jobs import Conflict, Jobs, QueueUnavailable, storage_lock

log = logging.getLogger("testrepair.api")
router = APIRouter(prefix="/api")
_settings_lock = Lock()
_probe_lock = Lock()
_loopback_hosts = ["localhost", "127.0.0.1", "[::1]"]
_dev_origins = {"http://localhost:5173", "http://127.0.0.1:5173"}
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
PatchID = Annotated[int, Query(gt=0)]


def _store(request: Request) -> AnalysisStore:
    return request.app.state.store


def _jobs(request: Request) -> Jobs:
    return request.app.state.jobs


def _detect(body: s.DetectInput):
    project = ProjectDetector().detect(Path(body.path), build_tool=body.build_tool)
    git = GitAnalyzer().inspect(project.path, base=body.base, head=body.head)
    if (body.base or body.head) and (not git.is_repository or git.comparison.status == "invalid_reference"):
        raise ValueError("Select Git references that can be resolved in this project.")
    return project, git


def _required_file(project: Path, filename: str | None) -> tuple[str, ...] | None:
    if filename is None:
        return None
    relative = Path(filename)
    target = (project / relative).resolve()
    if (relative.is_absolute() or relative.drive or not target.is_relative_to(project)
            or not target.is_file() or any(char in filename for char in "*?[]")):
        raise ValueError("Select a requirements file inside the project.")
    return (target.relative_to(project).as_posix(),)


@router.post("/projects/detect", response_model=s.Detection)
def detect_project(body: s.DetectInput):
    project, git = _detect(body)
    return execution_redactor().value({"project": asdict(project), "git": asdict(git)})


@router.get("/projects", response_model=s.Page[s.Project])
def projects(request: Request, limit: Limit = 20, offset: Offset = 0):
    return _store(request).projects(limit=limit, offset=offset)


@router.get("/projects/{project_id}", response_model=s.Project)
def project_detail(request: Request, project_id: int):
    items = _store(request).projects(project_id=project_id, limit=1)["items"]
    if not items:
        raise HTTPException(404, "Project not found.")
    return items[0]


@router.post("/analyses", response_model=s.Status, status_code=202)
def start_analysis(body: s.AnalysisInput, request: Request, response: Response):
    store = _store(request)
    project, git = _detect(body)
    if project.language not in {"python", "java"} or (
        project.java and project.java.status != "ready"
    ):
        raise ValueError("Select a supported Python or Java project and its build tool.")
    if project.language == "java" and body.test_path or project.language == "python" and (
        body.java_test or body.java_module or body.integration_tests
    ):
        raise ValueError("Use the test selection for the detected programming language.")
    root = Path(project.path)
    require_external_directory(store.directory, project.path, git, purpose="storage")
    requirements = _required_file(root, body.requirements_file)
    if body.base_analysis_id is not None:
        baseline = store.get_analysis(body.base_analysis_id)
        if (baseline["origin"] != "external" or Path(baseline["project"]["local_path"]) != root
                or not baseline["test_executions"]):
            raise ValueError("Select a saved test run from the same project as the baseline.")
    runtime = load_runtime_settings()

    def reserve(activity):
        return store.create_analysis(
            root, name=project.name, language=project.language, framework=project.test_framework,
            build_tool=project.dependency_manager, base_ref=git.comparison.base_ref,
            head_ref=git.comparison.head_ref or git.current_commit, working_tree_status=git.working_tree_status,
            options={"operation": "api", "project": asdict(project), "git": asdict(git)}, activity=activity,
        )

    def execute(analysis_id):
        return run_analysis(
            root, diagnose=True, propose_patch=body.propose_patch, storage_dir=store.directory,
            diagnostic_options={
                "backend": body.backend, "ai_timeout": runtime.provider_timeout,
                "ai_retries": runtime.provider_retries, "failover": runtime.failover,
                "base_analysis_id": body.base_analysis_id,
            },
            analysis_id=analysis_id, timeout=body.timeout or runtime.test_timeout, persist=True,
            workspace_mode="copy", keep_workspace=runtime.keep_workspace if body.keep_workspace is None else body.keep_workspace,
            build_tool=body.build_tool, git_base=body.base, git_head=body.head, test_path=body.test_path,
            java_test=body.java_test, java_module=body.java_module, integration_tests=body.integration_tests,
            requirements_globs=requirements,
        )

    status = _jobs(request).submit("analyze", execute, reserve=reserve)
    response.headers["Location"] = f"/api/analyses/{status['id']}/status"
    return status


@router.get("/analyses", response_model=s.Page[s.HistoryRow])
def history(
    request: Request, limit: Limit = 20, offset: Offset = 0,
    q: Annotated[str | None, Query(max_length=256)] = None, project_id: int | None = None,
    language: Literal["python", "java"] | None = None, category: s.Category | None = None,
    status: s.AnalysisState | None = None, execution_status: s.ExecutionState | None = None,
    since: date | None = None, until: date | None = None,
):
    if since and until and since > until:
        raise ValueError("Select an end date on or after the start date.")
    if until == date.max:
        raise ValueError("The end date is outside the supported range.")
    return _store(request).history_page(
        limit=limit, offset=offset, project=q, project_id=project_id, status=status, language=language,
        category=category, execution_status=execution_status,
        since=datetime.combine(since, time.min) if since else None,
        until=datetime.combine(until + timedelta(days=1), time.min) if until else None,
    )


@router.get("/analyses/{analysis_id}", response_model=s.Analysis)
def analysis_detail(request: Request, analysis_id: s.Identifier):
    return _store(request).get_analysis(analysis_id)


@router.get("/analyses/{analysis_id}/status", response_model=s.Status)
def analysis_status(request: Request, analysis_id: s.Identifier):
    return _store(request).analysis_status(analysis_id)


@router.post("/analyses/{analysis_id}/cancel", response_model=s.Status, status_code=202)
def cancel_analysis(request: Request, analysis_id: s.Identifier):
    return _jobs(request).cancel(analysis_id)


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(request: Request, analysis_id: s.Identifier):
    with _jobs(request).idle(analysis_id):
        if not _store(request).delete_analysis(analysis_id):
            raise AnalysisNotFound()
    return Response(status_code=204)


@router.get("/analyses/{analysis_id}/diagnosis", response_model=s.DiagnosisReport)
def diagnosis(request: Request, analysis_id: s.Identifier, execution_id: int | None = None):
    store = _store(request)
    try:
        return DiagnosticService(store).report(analysis_id, execution_id=execution_id)
    except ValueError:
        raise HTTPException(404, "There is no saved diagnosis for this execution.") from None


def _repair(store: AnalysisStore, analysis_id: str, patch_id: int) -> RepairService:
    store.analysis_status(analysis_id)
    service = RepairService(store)
    try:
        patch = store.get_patch(patch_id)
    except ValueError:
        raise HTTPException(404, "Patch not found for this analysis.") from None
    if patch["analysis_id"] != analysis_id or patch["details"].get("workflow_version") != 1:
        raise HTTPException(404, "Patch not found for this analysis.")
    return service


@router.get("/analyses/{analysis_id}/patch", response_model=s.PatchView)
def patch_detail(request: Request, analysis_id: s.Identifier, patch_id: PatchID | None = None):
    store = _store(request)
    analysis = store.get_analysis(analysis_id)
    proposals = [row for row in analysis["patches"] if row["details"].get("workflow_version") == 1]
    identifier = patch_id or (proposals[-1]["id"] if proposals else None)
    patch = _repair(store, analysis_id, identifier).show(identifier) if identifier else None
    return {"patch": patch, "validations": [row for row in analysis["validations"] if row["patch_id"] == identifier]}


@router.post("/analyses/{analysis_id}/patch/generate", response_model=s.Status, status_code=202)
def generate_patch(request: Request, analysis_id: s.Identifier, body: s.GenerateInput):
    store = _store(request)
    return _jobs(request).submit(
        "generate", lambda identifier: RepairService(store).generate(identifier, diagnosis_id=body.diagnosis_id),
        analysis_id=analysis_id,
    )


@router.post("/analyses/{analysis_id}/patch/approve", response_model=s.Patch)
@router.post("/analyses/{analysis_id}/patch/reject", response_model=s.Patch)
def review_patch(request: Request, analysis_id: s.Identifier, body: s.ReviewInput):
    with _jobs(request).idle(analysis_id):
        service = _repair(_store(request), analysis_id, body.patch_id)
        try:
            return service.review(body.patch_id, approve=request.url.path.endswith("/approve"), note=body.note)
        except ValueError as exc:
            raise Conflict(str(exc)) from None


@router.post("/analyses/{analysis_id}/patch/apply", response_model=s.Status, status_code=202)
def apply_patch(request: Request, analysis_id: s.Identifier, body: s.PatchInput):
    service = _repair(_store(request), analysis_id, body.patch_id)
    patch = service.patch(body.patch_id)
    if patch["review_status"] != "approved" or patch["application_status"] != "proposed":
        raise Conflict("Approve a proposed patch before applying it to a copy.")
    return _jobs(request).submit("apply", lambda _id: service.apply(body.patch_id), analysis_id=analysis_id)


@router.post("/analyses/{analysis_id}/patch/validate", response_model=s.Status, status_code=202)
def validate_patch(request: Request, analysis_id: s.Identifier, body: s.ValidateInput):
    service = _repair(_store(request), analysis_id, body.patch_id)
    patch = service.patch(body.patch_id)
    if patch["review_status"] != "approved" or patch["application_status"] != "applied":
        raise Conflict("Apply an approved patch to its copy before validation.")
    timeout = body.timeout or load_runtime_settings().test_timeout
    return _jobs(request).submit(
        "validate", lambda _id: service.validate(body.patch_id, trust_project=True, timeout=timeout),
        analysis_id=analysis_id,
    )


def _download(content: str | bytes, filename: str, media_type: str) -> Response:
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
    })


@router.get("/analyses/{analysis_id}/patch/export", response_class=Response)
def patch_export(request: Request, analysis_id: s.Identifier, patch_id: PatchID):
    service = _repair(_store(request), analysis_id, patch_id)
    return _download(service.show(patch_id)["diff"], f"patch-{patch_id}.diff", "text/x-diff")


@router.get("/analyses/{analysis_id}/report", response_model=s.Report)
def report(
    request: Request, analysis_id: s.Identifier, format: Literal["json", "markdown"] = "json",
    download: bool = False, patch_id: PatchID | None = None,
):
    store = _store(request)
    if patch_id is not None:
        _repair(store, analysis_id, patch_id)
    payload = repair_report(store, analysis_id, patch_id=patch_id)
    if format == "markdown":
        contents = render_markdown(payload)
        return _download(contents, f"analysis-{analysis_id}.md", "text/markdown") if download else Response(
            contents, media_type="text/markdown",
        )
    if download:
        return _download(json.dumps(payload, ensure_ascii=False, indent=2),
                         f"analysis-{analysis_id}.json", "application/json")
    return payload


@router.get("/analyses/{analysis_id}/artifacts", response_model=list[s.Artifact])
def artifacts(request: Request, analysis_id: s.Identifier):
    return _store(request).get_analysis(analysis_id)["artifacts"]


@router.get("/analyses/{analysis_id}/artifacts/{artifact_id}", response_class=Response)
def artifact_download(request: Request, analysis_id: s.Identifier, artifact_id: s.Identifier):
    store = _store(request)
    entry = next((item for item in store.get_analysis(analysis_id)["artifacts"] if item["id"] == artifact_id), None)
    if entry is None:
        raise HTTPException(404, "Artifact not found for this analysis.")
    content = store.read_artifact(analysis_id, artifact_id, max_bytes=32 * 1024 * 1024)
    return _download(content, entry["filename"], "application/octet-stream")


@router.get("/dashboard/summary", response_model=s.Dashboard)
def dashboard(request: Request):
    return _store(request).dashboard()


def _settings(store: AnalysisStore):
    configuration = ProviderConfiguration()
    providers = [configuration.public_settings(name) for name in DEFAULT_MODELS]
    for provider in providers:
        if provider["name"] != ACTIVE_PROVIDER:
            provider.update(enabled=False, state="provider_disabled")
    return {
        "providers": providers,
        "order": configuration.order, "runtime": load_runtime_settings(), "active_storage": str(store.directory),
        "overrides": [name for name in (
            "TESTREPAIR_STORAGE_DIR", "TESTREPAIR_PROVIDER_ORDER", "TESTREPAIR_TEST_TIMEOUT",
            "TESTREPAIR_PROVIDER_TIMEOUT", "TESTREPAIR_PROVIDER_RETRIES", "TESTREPAIR_PROVIDER_FAILOVER",
            "TESTREPAIR_KEEP_WORKSPACE", "GROQ_API_KEY", "TESTREPAIR_GROQ_MODEL", "TESTREPAIR_GROQ_FREE_TIER_CONFIRMED",
        ) if name in os.environ],
        "docker": doctor(directory=store.directory)["checks"]["docker"],
    }


@router.get("/settings/llm", response_model=s.Settings)
def settings(request: Request):
    return _settings(_store(request))


@router.put("/settings/llm", response_model=s.Settings)
def update_settings(body: s.SettingsInput, request: Request):
    store = _store(request)
    if body.runtime and body.runtime.storage_path:
        path = Path(body.runtime.storage_path).expanduser()
        if not path.is_absolute() or path.exists() and not path.is_dir():
            raise ValueError("Choose an absolute storage directory.")
        path = path.resolve()
        if any(path.is_relative_to(project) for project in store.known_project_paths()):
            raise ValueError("Choose a storage directory outside the known projects.")
        body.runtime.storage_path = str(path)
    with _settings_lock:
        if body.runtime:
            checked_file(config_directory() / "settings.json")
        if body.order is not None or body.providers:
            changes = [
                item.model_dump(exclude={"key"}) | {"key": item.key.get_secret_value() if item.key else None}
                for item in body.providers
            ]
            save_provider_settings(body.order, changes)
            store.set_redactor(execution_redactor())
        if body.runtime:
            save_runtime_settings(body.runtime)
    return _settings(store)


@router.post("/settings/llm/test", response_model=s.ConnectionTest)
def test_connection(body: s.ProbeInput):
    if body.provider != ACTIVE_PROVIDER:
        raise HTTPException(422, "Groq is the only supported provider.")
    if not _probe_lock.acquire(blocking=False):
        raise Conflict("A provider connection test is already running.")
    started = perf_counter()
    model = None
    try:
        provider = GroqProvider(ProviderConfiguration())
        model = provider.model_id
        response = provider.generate("Return a JSON object with the single field status set to ok.",
                                     timeout=load_runtime_settings().provider_timeout)
        try:
            valid = json.loads(response.raw_text) == {"status": "ok"}
        except (ValueError, RecursionError):
            valid = False
        reason = None if valid and not response.invalid_reason else "invalid_response"
    except ProviderError as exc:
        reason = exc.reason or "provider_unavailable"
    except (TimeoutError, OSError):
        reason = "provider_unavailable"
    finally:
        _probe_lock.release()
    payload = {"provider": body.provider, "status": "unavailable" if reason else "responded",
               "duration_seconds": perf_counter() - started, "reason": reason}
    log.info("%s", json.dumps({"event": "provider_probe", "model": model, **payload}))
    return payload


def _problem(status: int, code: str, message: str, **extra):
    return JSONResponse(status_code=status, content={"code": code, "message": message, **extra})


def create_app(directory: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        root = storage_directory(directory)
        with storage_lock(root), AnalysisStore(root, redact=execution_redactor()) as store:
            app.state.store = store
            app.state.jobs = jobs = Jobs(store)
            try:
                yield
            finally:
                jobs.close()

    app = FastAPI(title="TestRepair AI", version="1.0.0", lifespan=lifespan,
                  description="Local API for trusted Python and Java projects.")
    configured = {value.strip() for value in os.getenv("TESTREPAIR_API_ORIGINS", "").split(",") if value.strip()}
    origins = _dev_origins | configured
    app.add_middleware(CORSMiddleware, allow_origins=sorted(origins),
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"])

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        origin = request.headers.get("origin")
        same_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        if request.method in {"POST", "PUT", "DELETE", "PATCH"} and (
            origin is not None and origin not in origins and origin != same_origin
            or origin is None and request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return _problem(403, "origin_denied", "This operation requires an allowed local origin.")
        length = request.headers.get("content-length", "")
        if length.isdecimal() and int(length) > 64 * 1024:
            return _problem(413, "request_too_large", "The request exceeds the 64 KiB limit.")
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception as error:
            log.error("%s", json.dumps({"event": "api_error", "exception": type(error).__name__}))
            response = _problem(500, "internal_error", "The local API could not complete this operation.")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        log.info("%s", json.dumps({
            "event": "api_request", "method": request.method, "route": getattr(request.scope.get("route"), "path", "<unmatched>"),
            "status": response.status_code, "duration_ms": round((perf_counter() - started) * 1000, 1),
        }))
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_loopback_hosts)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, error):
        fields = [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in error.errors()]
        return _problem(422, "invalid_request", "Check the submitted fields.", fields=fields)

    @app.exception_handler(HTTPException)
    async def http_error(_request, error):
        return _problem(error.status_code, "not_found" if error.status_code == 404 else "http_error", str(error.detail))

    @app.exception_handler(LookupError)
    async def not_found(_request, _error):
        return _problem(404, "not_found", "The requested resource was not found.")

    @app.exception_handler(Conflict)
    async def conflict(_request, error):
        return _problem(409, "conflict", execution_redactor().text(str(error)))

    @app.exception_handler(ArtifactReadError)
    async def unavailable_artifact(_request, error):
        return _problem(409, "artifact_unavailable", execution_redactor().text(str(error)))

    @app.exception_handler(QueueUnavailable)
    async def unavailable_queue(_request, error):
        return _problem(503, "queue_unavailable", str(error))

    @app.exception_handler(ProviderError)
    async def provider_error(_request, error):
        return _problem(422, "provider_configuration", execution_redactor().text(str(error)))

    @app.exception_handler(ValueError)
    async def bad_input(_request, error):
        return _problem(422, "invalid_input", execution_redactor().text(str(error)))

    @app.get("/healthz", include_in_schema=False)
    def health(request: Request):
        _store(request)
        return {"status": "ok"}

    app.include_router(router)
    return app


app = create_app()
