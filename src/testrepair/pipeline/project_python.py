"""Choose and validate the interpreter used for an external pytest run."""

import json
import os
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

from testrepair.analysis.project_detector import ProjectInfo

from .external_process import child_environment, run_child

_PROBE = """
import json
import platform
import sys

info = dict(python_version=platform.python_version(), pytest_version=None)
if sys.version_info >= (3, 8):
    from importlib.metadata import PackageNotFoundError, version
    from importlib.util import find_spec
    if find_spec("pytest") is not None:
        try:
            info["pytest_version"] = version("pytest")
        except PackageNotFoundError:
            pass
print("TestRepair Python " + json.dumps(info))
"""
_VIRTUAL_NAMES = (".venv", "venv", "env")
_PYTHON_FLAGS = ("-I", "-B", "-X", "utf8")


@dataclass(frozen=True)
class PythonEnvironment:
    interpreter: str | None
    source: str
    python_version: str | None = None
    pytest_version: str | None = None
    issue: str | None = None
    error: str | None = None


def python_command(executable: Path | str, *arguments: str) -> tuple[str, ...]:
    return (str(executable), *_PYTHON_FLAGS, *arguments)


def _absolute(path: Path) -> Path:
    # Keep the virtualenv launcher path even when its executable is a symlink.
    return Path(os.path.abspath(path.expanduser()))


def _usable_file(path: Path) -> bool:
    return path.is_file() and (path.suffix.lower() == ".exe" if os.name == "nt" else os.access(path, os.X_OK))


def _constraints(requirement: str | None) -> SpecifierSet:
    if not requirement:
        return SpecifierSet()
    if requirement[0] not in "^~" or requirement.startswith("~="):
        return SpecifierSet(requirement)
    lower = Version(requirement[1:])
    release = list(lower.release)
    if requirement[0] == "^":
        position = next((index for index, part in enumerate(release) if part), len(release) - 1)
    else:
        position = 1 if len(release) > 1 else 0
    upper = ".".join(map(str, [*release[:position], release[position] + 1]))
    return SpecifierSet(f">={lower},<{upper}")


def _probe(
    project: ProjectInfo, executable: Path, source: str, scratch: Path, *,
    pin: Version | None = None, cwd: Path | None = None, private_profile: bool = False,
) -> PythonEnvironment:
    candidate = PythonEnvironment(str(executable), source)
    if not _usable_file(executable):
        return replace(candidate, issue="invalid_interpreter", error="The selected Python executable is missing or unusable.")
    process = run_child(
        python_command(executable, "-c", _PROBE), cwd=cwd or Path(project.path),
        env=child_environment(executable, scratch, workspace=cwd, private_profile=private_profile), timeout=6,
    )
    if process.stop_reason == "cancelled":
        return replace(candidate, issue="cancelled", error="Interpreter check was interrupted.")
    prefix = "TestRepair Python "
    try:
        if process.returncode != 0 or process.stop_reason is not None:
            raise ValueError()
        text = next(line[len(prefix):] for line in reversed(process.stdout.splitlines()) if line.startswith(prefix))
        data = json.loads(text)
        version = Version(data["python_version"])
        pytest_version = data["pytest_version"]
        if pytest_version is not None:
            Version(pytest_version)
    except (KeyError, StopIteration, TypeError, ValueError):
        return replace(candidate, issue="invalid_interpreter",
                       error="The selected interpreter did not pass the Python environment check.")
    candidate = replace(candidate, python_version=str(version), pytest_version=pytest_version)
    if version < Version("3.8") or version.major != 3 or not _constraints(project.requires_python).contains(
        version, prereleases=True,
    ) or (pin is not None and version.release[:len(pin.release)] != pin.release):
        return replace(candidate, issue="incompatible_python",
                       error="The selected Python version is incompatible with the project requirements or runner.")
    if pytest_version is None:
        return replace(candidate, issue="pytest_missing", error="pytest is unavailable in the selected Python environment.")
    return candidate


def _local_environment(project: ProjectInfo, *, require_marker: bool = False) -> Path | None:
    root = Path(project.path)
    for name in dict.fromkeys([*_VIRTUAL_NAMES, *(env.path for env in project.virtual_environments)]):
        candidate = root / name
        if require_marker and not (candidate / "pyvenv.cfg").is_file() and not _usable_file(_venv_interpreter(candidate)):
            continue
        if candidate.is_dir() or candidate.is_symlink():
            return candidate
    return None


def _venv_interpreter(directory: Path) -> Path:
    locations = (
        (directory / "Scripts" / "python.exe",) if os.name == "nt" else
        (directory / "bin" / "python", directory / "bin" / "python3")
    )
    return next((path for path in locations if _usable_file(path)), locations[0])


def _system_interpreters(root: Path, pin: Version | None) -> list[Path]:
    names = ["python3", "python"]
    if pin is not None:
        names.insert(0, f"python{pin.major}.{pin.minor}")
    suffix = ".exe" if os.name == "nt" else ""
    paths = [Path(getattr(sys, "_base_executable", None) or sys.executable)]
    for entry in os.get_exec_path():
        directory = Path(entry.strip('"'))
        if directory.is_absolute() and directory.name.lower() != "windowsapps":
            paths.extend(directory / f"{name}{suffix}" for name in names)
            paths.extend(sorted(
                (path for path in directory.glob(f"python3.*{suffix}")
                 if re.fullmatch(r"python3\.\d+" + re.escape(suffix), path.name)),
                reverse=True,
            ))
    candidates = []
    seen = set()
    for path in paths:
        try:
            resolved = path.resolve()
            if (resolved in seen or not _usable_file(path)
                    or path.is_relative_to(root) or resolved.is_relative_to(root)):
                continue
            if any((parent / "pyvenv.cfg").is_file() for parent in (path.parent, path.parent.parent)):
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        seen.add(resolved)
        candidates.append(_absolute(path))
        if len(candidates) >= 8:
            break
    return candidates


def select_python(
    project: ProjectInfo, explicit: Path | None, scratch: Path, *, cwd: Path | None = None, private_profile: bool = False,
) -> PythonEnvironment:
    if explicit is not None:
        return _probe(project, _absolute(explicit), "explicit", scratch, cwd=cwd, private_profile=private_profile)
    if (local := _local_environment(project, require_marker=cwd is not None)) is not None:
        return _probe(project, _venv_interpreter(local), "virtualenv", scratch, cwd=cwd, private_profile=private_profile)
    pin = None
    if project.python_version_source == ".python-version" and project.python_version:
        try:
            pin = Version(project.python_version)
        except InvalidVersion:
            pass
    missing = None
    for executable in _system_interpreters(Path(project.path), pin):
        result = _probe(project, executable, "system", scratch, pin=pin, cwd=cwd, private_profile=private_profile)
        if result.issue in {None, "cancelled"}:
            return result
        if result.issue == "pytest_missing" and missing is None:
            missing = result
    return missing or PythonEnvironment(
        None, "system", issue="missing_interpreter",
        error="No compatible system Python was found. Supply an interpreter with --python.",
    )
