"""Inspect the local CLI environment without running project code or calling a provider."""

import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

from .ai.configuration import DEFAULT_MODELS, ProviderConfiguration, provider_redactor
from .ai.provider import ProviderError
from .analysis.git_analyzer import _git_executable
from .analysis.project_detector import ProjectDetector
from .persistence.database import storage_directory

_DIST = "testrepair-ai"
_LOCAL_DOCKER = re.compile(r"(?:npipe:////\./pipe/[A-Za-z0-9_.-]+|unix:///[^/\r\n][^\r\n]*)")
_DOCKER_CONTEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


def _item(status: str, detail: str, **data) -> dict:
    return {"status": status, "detail": detail, **data}


def _command(executable: Path, *arguments: str) -> str | None:
    try:
        result = subprocess.run(
            [str(executable), *arguments], cwd=executable.parent, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace", timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _docker_path(excluded: Path) -> Path | None:
    name = "docker.exe" if os.name == "nt" else "docker"
    for entry in os.get_exec_path():
        directory = Path(entry.strip('"'))
        if directory.is_absolute():
            try:
                executable = (directory / name).resolve(strict=True)
                if not executable.is_relative_to(excluded) and executable.is_file() and os.access(executable, os.X_OK):
                    return executable
            except (OSError, RuntimeError, ValueError):
                continue
    return None


def _docker(executable: Path | None) -> dict:
    limits = {"validation_mode": "trusted_workspace_copy", "container_execution_available": False}
    if executable is None:
        return _item("NOT CONFIGURED", "Docker CLI was not found. Validation uses a copy with host account permissions.", **limits)
    host = os.getenv("DOCKER_HOST")
    if host and not os.getenv("DOCKER_CONTEXT"):
        endpoint, options = host, ("--host", host)
    else:
        context = _command(executable, "context", "show")
        if not context or not _DOCKER_CONTEXT.fullmatch(context):
            return _item("WARNING", "Docker CLI found. The active context could not be read.", **limits)
        endpoint = _command(executable, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}", context)
        options = ("--context", context)
    if not endpoint or not _LOCAL_DOCKER.fullmatch(endpoint):
        return _item("WARNING", "Docker CLI found. Only local socket endpoints are checked.", **limits)
    version = _command(executable, *options, "version", "--format", "{{.Server.Version}}")
    if not version or not re.fullmatch(r"[A-Za-z0-9.+-]{1,80}", version):
        return _item("WARNING", "Docker CLI found. The local daemon was unreachable.", **limits)
    return _item("OK", "The local daemon responded. TestRepair validation still uses a workspace copy.", server_version=version, **limits)


def _installed(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _dependencies() -> dict:
    try:
        requirements = [Requirement(line) for line in metadata.requires(_DIST) or []]
    except metadata.PackageNotFoundError:
        return _item("ERROR", "Install TestRepair to check its dependency requirements.", packages={})
    packages = {}
    for requirement in requirements:
        if requirement.marker and not requirement.marker.evaluate():
            continue
        version = _installed(requirement.name)
        packages[requirement.name] = {
            "required": str(requirement.specifier), "installed": version,
            "status": "OK" if version is not None and version in requirement.specifier else "ERROR",
        }
    missing = [name for name, check in packages.items() if check["status"] == "ERROR"]
    detail = "Installed dependencies meet TestRepair's requirements." if not missing else "Missing or incompatible dependencies: " + ", ".join(missing)
    return _item("ERROR" if missing else "OK", detail, packages=packages)


def _database(path: Path) -> dict:
    try:
        with closing(sqlite3.connect(":memory:")) as connection:
            connection.execute("SELECT 1").fetchone()
    except sqlite3.Error:
        return _item("ERROR", "The SQLite runtime probe failed.")
    try:
        if path.resolve() != path or (path.exists() and not path.is_file()):
            return _item("ERROR", "Choose an unlinked regular database file in the storage directory.")
        if not path.exists():
            return _item("NOT CONFIGURED", "SQLite works. The storage directory has no database yet.", runtime=sqlite3.sqlite_version)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as connection:
            revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
            connection.execute("SELECT id FROM analyses LIMIT 1").fetchone()
        if not revision:
            return _item("ERROR", "The database has no recorded schema revision.")
    except (OSError, RuntimeError, sqlite3.Error):
        return _item("ERROR", "The TestRepair database schema could not be read.")
    return _item("OK", "The TestRepair database was read successfully.", runtime=sqlite3.sqlite_version, revision=revision[0])


def _directory(path: Path, *, stored: bool = False) -> dict:
    try:
        if path.resolve() != path or (path.exists() and not path.is_dir()):
            return _item("ERROR", "Choose an unlinked directory.", path=str(path))
        if not path.exists():
            return _item("NOT CONFIGURED", "This directory will be created by a saved run.", path=str(path))
        if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            return _item("WARNING", "Directory access appears restricted.", path=str(path))
    except (OSError, RuntimeError):
        return _item("ERROR", "The directory could not be inspected.", path=str(path))
    return _item("OK", "The directory is present.", path=str(path), **({"access": "advisory"} if stored else {}))


def _providers() -> dict:
    try:
        configuration = ProviderConfiguration()
        order = configuration.order
    except ProviderError:
        return _item("WARNING", "Provider configuration could not be read or is invalid.", providers={})
    providers = {}
    for name in (*DEFAULT_MODELS, "ollama"):
        if name not in order:
            providers[name] = _item("NOT CONFIGURED", "Disabled.", connectivity="not_checked")
            continue
        try:
            model = configuration.model(name)
            if name != "ollama":
                configuration.credentials(name)
        except ProviderError as error:
            configured = error.reason not in {"missing_credentials", "invalid_local_model"}
            providers[name] = _item("WARNING" if configured else "NOT CONFIGURED",
                                    "Local configuration check did not pass.", reason=error.reason, connectivity="not_checked")
        else:
            providers[name] = _item("OK", "Local configuration passed. Connectivity was not tested.", model=model,
                                    connectivity="not_checked")
    statuses = {entry["status"] for entry in providers.values()}
    status = "WARNING" if "WARNING" in statuses else "OK" if "OK" in statuses else "NOT CONFIGURED"
    return _item(status, "Configuration only. Deterministic diagnosis is available offline.", order=list(order), providers=providers)


def doctor(project_path: Path | None = None, *, directory: Path | None = None) -> dict:
    storage = storage_directory(directory)
    root = project_path.resolve() if project_path else Path.cwd().resolve()
    release = ".".join(map(str, sys.version_info[:3]))
    distribution = _installed(_DIST)
    pytest = _installed("pytest")
    git = _git_executable(root)
    git_version = _command(git, "--version") if git else None
    if project_path is None:
        project = _item("OK", "Python and Java project detection are available. Pass a path to inspect its markers.")
    else:
        try:
            detected = ProjectDetector().detect(project_path)
        except (OSError, RuntimeError, ValueError):
            project = _item("ERROR", "The project path could not be inspected.")
        else:
            supported = detected.language == "python" or bool(detected.java and detected.java.status == "ready")
            project = _item(
                "OK" if supported else "WARNING", "Project markers inspected.",
                path=detected.path, language=detected.language, test_framework=detected.test_framework,
                dependency_manager=detected.dependency_manager, configuration_files=detected.configuration_files,
                **({"java": detected.java.status, "java_version_requirement": detected.java.java_version} if detected.java else {}),
            )
    checks = {
        "python": _item("OK" if sys.version_info >= (3, 11) else "ERROR", f"Python {release}", executable=sys.executable),
        "testrepair": _item("OK" if distribution else "ERROR", f"TestRepair AI {distribution}" if distribution else "Distribution metadata was not found."),
        "pytest": _item("OK" if pytest else "ERROR", f"pytest {pytest}" if pytest else "pytest was not found in this environment."),
        "dependencies": _dependencies(),
        "sqlite": _database(storage / "testrepair.db"),
        "workspace": _directory(storage / "results", stored=True),
        "artifacts": _directory(storage / "artifacts", stored=True),
        "git": _item("OK" if git_version else "WARNING", git_version or "Git is unavailable. Non-Git Python runs are supported."),
        "project_detection": project,
        "providers": _providers(),
        "docker": _docker(_docker_path(root)),
    }
    return provider_redactor().value({"storage_directory": str(storage), "checks": checks})
