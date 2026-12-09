"""Detect Python and Java metadata without importing or running the target project."""

import ast
import configparser
import os
import re
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet

from .java_project import JavaProject, descriptors, java_markers, java_project

_PYTEST_FILES = (
    "pytest.toml", ".pytest.toml", "pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg",
)
_DEPENDENCY_FILES = (
    "requirements.txt", "uv.lock", "poetry.lock", "pdm.lock", "Pipfile", "Pipfile.lock",
)
_MARKERS = (*_PYTEST_FILES, *_DEPENDENCY_FILES, "setup.py", ".python-version")
_READ_LIMIT = 256 * 1024
_ENTRY_LIMIT = 4096
_IGNORE_DIRS = {"build", "dist", "__pycache__", "node_modules", "venv", "env", "site-packages"}
_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:(?:a|b|rc)\d+|[-+]dev)?", re.ASCII)
_VIRTUALENV_VERSION = re.compile(r"(\d+\.\d+\.\d+)\.final\.0", re.ASCII)
_PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_BACKEND = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*(?::[A-Za-z_][A-Za-z0-9_.]*)?")
_PYTEST_EXTRAS = {"pytest", "pytest-cov", "pytest-django", "pytest-xdist", "pytest-asyncio"}


@dataclass(frozen=True)
class VirtualEnvironment:
    path: str
    python_version: str | None
    interpreter: str | None


@dataclass(frozen=True)
class PytestConfiguration:
    file: str
    testpaths: list[str]


@dataclass(frozen=True)
class ProjectInfo:
    path: str
    name: str
    language: str | None
    python_version: str | None
    python_version_source: str | None
    requires_python: str | None
    test_framework: str | None
    dependency_manager: str | None
    build_backend: str | None
    source_directory: str | None
    test_directories: list[str]
    configuration_files: list[str]
    dependency_files: list[str]
    pytest: PytestConfiguration | None
    virtual_environments: list[VirtualEnvironment]
    warnings: list[str]
    java: JavaProject | None = None


def project_directory(path: str | Path) -> Path:
    try:
        root = Path(path).expanduser().resolve(strict=True)
        if root.is_dir():
            return root
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError("Project path must be an existing, accessible directory.")


def _table(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _inside(root: Path, path: Path) -> Path | None:
    try:
        resolved = (root / path).resolve()
        return resolved if resolved.is_relative_to(root) else None
    except (OSError, RuntimeError, ValueError):
        return None


def _read(path: Path) -> str:
    with path.open("rb") as reader:
        payload = reader.read(_READ_LIMIT + 1)
    if len(payload) > _READ_LIMIT:
        raise ValueError("File exceeds the inspection limit.")
    return payload.decode("utf-8-sig")


def _read_ini(text: str) -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(text)
    return config


def _section(config: object, section: str) -> dict:
    if isinstance(config, configparser.ConfigParser) and config.has_section(section):
        return dict(config[section])
    return {}


def _valid_string(value: object, pattern: re.Pattern) -> str | None:
    return value if isinstance(value, str) and len(value) <= 256 and pattern.fullmatch(value) else None


def _python_constraint(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 128:
        return None
    try:
        return str(SpecifierSet(value)) or None
    except InvalidSpecifier:
        # Poetry supports caret and tilde constraints in addition to PEP 440.
        return _valid_string(value, re.compile(r"[\^~]\d+(?:\.\d+){0,2}"))


def _contains_pytest(values: object) -> bool:
    if not isinstance(values, (tuple, list)):
        return False
    for value in values:
        if not isinstance(value, str):
            continue
        try:
            name = Requirement(re.split(r"\s+#", value, maxsplit=1)[0]).name.lower().replace("_", "-")
        except InvalidRequirement:
            continue
        if name in _PYTEST_EXTRAS:
            return True
    return False


def _dependency_manager(files: dict[str, Path], tool: dict, project: bool) -> str | None:
    for manager, lockfile in (("uv", "uv.lock"), ("poetry", "poetry.lock"), ("pdm", "pdm.lock")):
        if lockfile in files:
            return manager
    if {"Pipfile", "Pipfile.lock"} & files.keys():
        return "pipenv"
    for manager in ("poetry", "pdm", "uv"):
        if isinstance(tool.get(manager), dict):
            return manager
    if project or {"requirements.txt", "setup.py", "setup.cfg"} & files.keys():
        return "pip"
    return None


def _pytest_settings(configs: dict[str, object]) -> tuple[str | None, dict]:
    for name in _PYTEST_FILES:
        if name not in configs:
            continue
        config = configs[name]
        if name in {"pytest.toml", ".pytest.toml"}:
            return name, _table(_table(config).get("pytest"))
        if name in {"pytest.ini", ".pytest.ini"}:
            return name, _section(config, "pytest")
        if name == "pyproject.toml":
            tool = _table(_table(config).get("tool"))
            pytest = tool.get("pytest")
            if isinstance(pytest, dict):
                return name, _table(pytest.get("ini_options")) if "ini_options" in pytest else pytest
        else:
            section = "pytest" if name == "tox.ini" else "tool:pytest"
            if isinstance(config, configparser.ConfigParser) and config.has_section(section):
                return name, _section(config, section)
    return None, {}


def _test_paths(root: Path, configured: object) -> tuple[list[str], bool]:
    if configured is None:
        return [], False
    if isinstance(configured, str):
        try:
            configured = shlex.split(configured)
        except ValueError:
            return [], True
    if not isinstance(configured, list):
        return [], True
    paths = []
    skipped = False
    for value in configured:
        candidate = _inside(root, Path(value)) if isinstance(value, str) and value else None
        if candidate is None or not (candidate.is_dir() or candidate.is_file()):
            skipped = True
            continue
        relative = candidate.relative_to(root).as_posix()
        if relative not in paths:
            paths.append(relative)
    return paths, skipped


def _environments(root: Path) -> list[VirtualEnvironment]:
    candidates = [root / name for name in (".venv", "venv", "env")]
    with os.scandir(root) as entries:
        for index, entry in enumerate(entries):
            if index == _ENTRY_LIMIT:
                break
            if entry.is_dir(follow_symlinks=False) and entry.name not in {".git", ".venv", "venv", "env"}:
                candidates.append(Path(entry.path))
    environments = []
    for candidate in candidates:
        if candidate.is_symlink():
            continue
        config = _inside(root, candidate / "pyvenv.cfg")
        if config is None or not config.is_file():
            continue
        try:
            values = _section(_read_ini("[venv]\n" + _read(config)), "venv")
        except (OSError, ValueError, configparser.Error):
            values = {}
        version_info = values.get("version_info", "")
        version = _valid_string(values.get("version"), _VERSION) or _valid_string(version_info, _VERSION)
        if version is None and (match := _VIRTUALENV_VERSION.fullmatch(version_info)):
            version = match[1]
        interpreter = next((path for path in (
            candidate / "Scripts" / "python.exe", candidate / "bin" / "python", candidate / "bin" / "python3",
        ) if path.is_file()), None)
        environments.append(VirtualEnvironment(
            candidate.relative_to(root).as_posix(), version,
            interpreter.relative_to(root).as_posix() if interpreter else None,
        ))
    return sorted(environments, key=lambda env: (env.path not in {".venv", "venv", "env"}, env.path))


def _source_directory(root: Path, tool: dict, setup: dict) -> str:
    setuptools = _table(tool.get("setuptools"))
    candidates = [_table(setuptools.get("package-dir")).get("")]
    for line in setup.get("package_dir", "").splitlines():
        package, separator, directory = line.partition("=")
        if separator and not package.strip():
            candidates.append(directory.strip())
            break
    where = _table(_table(setuptools.get("packages")).get("find")).get("where")
    if isinstance(where, list):
        candidates.extend(where)
    poetry_packages = _table(tool.get("poetry")).get("packages")
    if isinstance(poetry_packages, list):
        candidates.extend(_table(package).get("from") for package in poetry_packages)
    candidates.append("src")
    for value in candidates:
        if isinstance(value, str) and value:
            directory = _inside(root, Path(value))
            if directory is not None and directory.is_dir():
                return directory.relative_to(root).as_posix()
    return "."


def _python_sample(root: Path, environments: list[VirtualEnvironment]) -> list[Path]:
    python_files = []
    blocked = _IGNORE_DIRS | {env.path for env in environments}
    visited = 0

    def visit(directory: Path, depth: int) -> None:
        nonlocal visited
        with os.scandir(directory) as entries:
            for entry in entries:
                if visited >= _ENTRY_LIMIT:
                    return
                visited += 1
                if entry.name.startswith(".") or entry.name in blocked:
                    continue
                if entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in {".py", ".pyi"}:
                    python_files.append(Path(entry.path))
                elif depth < 3 and entry.is_dir(follow_symlinks=False):
                    child = _inside(root, Path(entry.path))
                    if child is not None:
                        visit(child, depth + 1)

    visit(root, 0)
    return python_files


def _test_framework(python_files: list[Path]) -> tuple[str | None, list[Path]]:
    candidates = [
        path for path in python_files
        if path.suffix == ".py" and (path.name.startswith("test_") or path.name.endswith("_test.py"))
    ]
    discovered = set()
    for path in candidates[:32]:
        try:
            tree = ast.parse(_read(path))
        except (OSError, ValueError, SyntaxError, RecursionError):
            continue
        local = set()
        has_test = False
        for node in tree.body:
            if isinstance(node, ast.Import):
                local.update(item.name.split(".", 1)[0] for item in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                local.add(node.module.split(".", 1)[0])
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                has_test = True
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                has_test |= any(
                    isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name.startswith("test_")
                    for member in node.body
                )
        if has_test and "unittest" not in local:
            local.add("pytest")
        discovered.update(local)
    framework = "pytest" if "pytest" in discovered else "unittest" if "unittest" in discovered else None
    return framework, candidates


def _java_project(root: Path, found: dict[str, list[str]], build_tool: str | None) -> ProjectInfo:
    warnings = []
    metadata = java_project(root, found, build_tool, warnings)
    return ProjectInfo(
        path=str(root), name=root.name, language="java",
        python_version=None, python_version_source=None, requires_python=None,
        test_framework="junit", dependency_manager=build_tool, build_backend=None,
        source_directory=metadata.source_directories[0] if len(metadata.source_directories) == 1 else None,
        test_directories=metadata.test_directories,
        configuration_files=[name for names in found.values() for name in names] + metadata.wrappers,
        dependency_files=found.get(build_tool, []), pytest=None, virtual_environments=[], warnings=warnings, java=metadata,
    )


class ProjectDetector:
    def detect(self, path: Path | str, *, build_tool: str | None = None) -> ProjectInfo:
        root = project_directory(path)
        java = descriptors(root)
        if build_tool is not None:
            if build_tool not in java:
                raise ValueError("The selected build tool has no supported descriptor in the project directory.")
            return _java_project(root, java, build_tool)
        warnings = []
        files = {}
        for name in _MARKERS:
            found = _inside(root, Path(name))
            if found is not None and found.is_file():
                files[name] = found
            elif (root / name).is_symlink() or (root / name).exists():
                warnings.append(f"Skipped unsupported or out-of-project marker {name}.")
        if not files and (java or java_markers(root)):
            return _java_project(root, java, next(iter(java)) if len(java) == 1 else None)
        configs = {}
        for name in (*_PYTEST_FILES, "requirements.txt", ".python-version"):
            if name not in files:
                continue
            try:
                content = _read(files[name])
                suffix = Path(name).suffix
                configs[name] = (
                    tomllib.loads(content) if suffix == ".toml" else
                    _read_ini(content) if suffix in {".ini", ".cfg"} else content
                )
            except (OSError, ValueError, configparser.Error, RecursionError):
                warnings.append(f"Could not safely read or parse {name}.")

        pyproject = _table(configs.get("pyproject.toml"))
        project = _table(pyproject.get("project"))
        tool = _table(pyproject.get("tool"))
        poetry = _table(tool.get("poetry"))
        setup = _section(configs.get("setup.cfg"), "options")

        environments = _environments(root)
        version_source = None
        version_text = configs.get(".python-version", "")
        version = next((
            found for line in version_text.splitlines()
            if (found := _valid_string(line.partition("#")[0].strip(), _VERSION))
        ), None)
        if version:
            version_source = ".python-version"
        else:
            for env in environments:
                if env.python_version:
                    version, version_source = env.python_version, f"{env.path}/pyvenv.cfg"
                    break

        pytest_file, pytest_options = _pytest_settings(configs)
        configured_paths, skipped = _test_paths(root, pytest_options.get("testpaths"))
        if skipped:
            warnings.append("Ignored unresolved or out-of-project pytest testpaths entries.")
        python_files = _python_sample(root, environments)
        inferred_framework, samples = _test_framework(python_files)
        pytest_dependency = any(_contains_pytest(value) for value in (
            configs.get("requirements.txt", "").splitlines(), project.get("dependencies"),
            setup.get("install_requires", "").splitlines(),
            _section(configs.get("tox.ini"), "testenv").get("deps", "").splitlines(),
            *_table(project.get("optional-dependencies")).values(),
            *_table(pyproject.get("dependency-groups")).values(),
            list(_table(poetry.get("dependencies"))), list(_table(poetry.get("dev-dependencies"))),
            *(list(_table(_table(group).get("dependencies"))) for group in _table(poetry.get("group")).values()),
        ))
        framework = "pytest" if pytest_file or pytest_dependency else inferred_framework
        test_directories = []
        for relative in configured_paths:
            target = root / relative
            directory = target if target.is_dir() else target.parent
            resolved = directory.relative_to(root).as_posix()
            if resolved not in test_directories:
                test_directories.append(resolved)
        if not test_directories:
            test_directories = [
                name for name in ("tests", "test")
                if (directory := _inside(root, Path(name))) is not None and directory.is_dir()
            ]
        if not test_directories:
            test_directories = sorted({sample.parent.relative_to(root).as_posix() for sample in samples})

        is_python = bool(files or environments or python_files)
        if not is_python:
            warnings.append("No Python project markers were found.")
        name = (
            _valid_string(project.get("name"), _PACKAGE) or _valid_string(poetry.get("name"), _PACKAGE)
            or _valid_string(_section(configs.get("setup.cfg"), "metadata").get("name"), _PACKAGE) or root.name
        )
        return ProjectInfo(
            path=str(root), name=name, language="python" if is_python else None,
            python_version=version, python_version_source=version_source,
            requires_python=_python_constraint(
                project.get("requires-python") or setup.get("python_requires") or _table(poetry.get("dependencies")).get("python")
            ),
            test_framework=framework,
            dependency_manager=_dependency_manager(files, tool, "project" in pyproject or "build-system" in pyproject),
            build_backend=_valid_string(_table(pyproject.get("build-system")).get("build-backend"), _BACKEND),
            source_directory=_source_directory(root, tool, setup) if is_python else None,
            test_directories=test_directories,
            configuration_files=[name for name in _MARKERS if name in files],
            dependency_files=[name for name in _DEPENDENCY_FILES if name in files],
            pytest=PytestConfiguration(pytest_file, configured_paths) if pytest_file else None,
            virtual_environments=environments, warnings=warnings,
        )
