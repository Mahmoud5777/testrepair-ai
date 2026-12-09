"""Select an installed JVM build tool and locate fresh reports in a project copy."""

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from .external_process import child_environment
from testrepair.analysis.java_project import WRAPPERS, local_path

from .workspace import is_link


_JAVA = "java.exe" if os.name == "nt" else "java"
_JAVAC = "javac.exe" if os.name == "nt" else "javac"
_LAUNCHERS = {"maven": "mvn", "gradle": "gradle"}
_IDENTIFIER = r"[A-Za-z_$][A-Za-z0-9_$]*"
_TEST_FILTER = re.compile(rf"{_IDENTIFIER}(?:\.{_IDENTIFIER})*(?:#{_IDENTIFIER})?")
_MODULE_FILTER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")
_BATCH_META = re.compile(r'[&|<>^%!"\r\n]')


@dataclass(frozen=True)
class JavaTestRequest:
    selection: str | None = None
    module: str | None = None
    integration: bool = False
    compile_only: bool = False

    def __post_init__(self) -> None:
        if self.selection is not None and not _TEST_FILTER.fullmatch(self.selection):
            raise ValueError("Use a Java class or fully qualified Class#method selector.")
        if self.module is not None and not _MODULE_FILTER.fullmatch(self.module):
            raise ValueError("Use a relative Java module path without traversal.")
        if self.module is not None and self.selection is None:
            raise ValueError("A Java module selector requires --java-test.")


@dataclass(frozen=True)
class JavaEnvironment:
    build_tool: str | None
    executable: str | None = None
    java_home: str | None = None
    java_version: str | None = None
    issue: str | None = None
    error: str | None = None
    launcher: str | None = None

    def command(self, request: JavaTestRequest, scratch: Path, repository: Path) -> tuple[str, ...]:
        if self.executable is None:
            raise ValueError("The Java build tool is unavailable.")
        if self.build_tool == "maven":
            settings = scratch / "maven-settings.xml"
            settings.write_text('<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0"/>', encoding="utf-8")
            flags = ["-o", "-B", "-ntp", "-s", str(settings), "-gs", str(settings), f"-Dmaven.repo.local={repository}"]
            if request.module:
                flags.extend(("-pl", request.module, "-am"))
            if request.selection:
                property_name = "it.test" if request.integration else "test"
                flags.append(f"-D{property_name}={request.selection}")
                if request.module:
                    flags.append(f"-D{'failsafe' if request.integration else 'surefire'}.failIfNoSpecifiedTests=false")
            phase = "test-compile" if request.compile_only else "verify" if request.integration else "test"
            args = [*flags, phase]
        else:
            prefix = ":" + request.module.replace("/", ":") + ":" if request.module else ""
            if request.compile_only:
                tasks = ["testClasses"]
                if request.integration:
                    tasks.append("integrationTestClasses")
            elif request.selection and request.integration:
                tasks = [prefix + "integrationTest"]
            else:
                tasks = [prefix + "test"]
                if request.integration:
                    tasks.append("integrationTest")
            args = ["--offline", "--no-daemon", "--console=plain", "-Porg.gradle.java.installations.auto-download=false", *tasks]
            if request.selection:
                args.extend(("--tests", request.selection.replace("#", ".")))
        command = (self.executable, *args)
        if os.name == "nt" and Path(self.executable).suffix.lower() in {".cmd", ".bat"} and (
            any(_BATCH_META.search(argument) for argument in command)
            or any("(" in argument or ")" in argument for argument in command if " " not in argument)
        ):
            raise ValueError("A batch launcher path or argument contains unsupported command characters.")
        return command


def _find_on_path(names: tuple[str, ...], original: Path) -> Path | None:
    for entry in os.get_exec_path():
        directory = Path(entry.strip('"'))
        if not directory.is_absolute() or directory.is_relative_to(original):
            continue
        for name in names:
            try:
                executable = (directory / name).resolve(strict=True)
            except (OSError, RuntimeError, ValueError):
                continue
            if not executable.is_relative_to(original) and executable.is_file() and os.access(executable, os.X_OK):
                return executable
    return None


def _jdk_version(home: Path) -> str | None:
    try:
        with (home / "release").open(encoding="utf-8") as source:
            match = re.search(r'(?m)^JAVA_VERSION="([0-9][0-9A-Za-z.+_-]*)"$', source.read(16_384))
            return match[1] if match else None
    except (OSError, UnicodeError):
        return None


def select_java(original: Path, workspace: Path, build_tool: str, explicit: Path | None) -> JavaEnvironment:
    launcher = _LAUNCHERS[build_tool]
    names = (f"{launcher}.exe", f"{launcher}.cmd", f"{launcher}.bat") if os.name == "nt" else (launcher,)
    wrapper = local_path(workspace, WRAPPERS[build_tool][os.name == "nt"])
    if wrapper is not None and not (wrapper.is_file() and os.access(wrapper, os.X_OK)):
        wrapper = None
    executable = wrapper or _find_on_path(names, original)
    if executable is None:
        return JavaEnvironment(
            build_tool, issue="missing_java_build_tool",
            error=f"Install and configure {build_tool} outside the project before running a Java workspace.",
        )
    configured = explicit or os.getenv("JAVA_HOME")
    compiler = None if configured else _find_on_path((_JAVAC,), original)
    home = Path(configured).expanduser().resolve() if configured else (
        compiler.parent.parent if compiler is not None else None
    )
    if home is None or not all(
        (path := home / "bin" / name).is_file() and os.access(path, os.X_OK) for name in (_JAVA, _JAVAC)
    ):
        return JavaEnvironment(
            build_tool, str(executable), issue="missing_jdk",
            error="A JDK with java and javac is required. Set JAVA_HOME or pass --java-home.",
        )
    return JavaEnvironment(build_tool, str(executable), str(home), _jdk_version(home),
                           launcher="wrapper" if wrapper else "installed")


def _cache_directory(setting: str, original: Path, fallback: Path) -> Path:
    configured = os.getenv(setting)
    path = Path(configured).expanduser() if configured else fallback
    if not path.is_absolute() or path.resolve().is_relative_to(original):
        raise ValueError(f"{setting} must designate a directory outside the project.")
    return path.resolve()


def maven_repository(original: Path) -> Path:
    return _cache_directory("TESTREPAIR_MAVEN_REPOSITORY", original, Path.home() / ".m2" / "repository")


def java_environment(runtime: JavaEnvironment, scratch: Path, original: Path, workspace: Path) -> dict[str, str]:
    env = child_environment(Path(runtime.java_home) / "bin" / _JAVA, scratch, workspace=workspace, private_profile=True)
    env["JAVA_HOME"] = runtime.java_home
    if runtime.build_tool == "gradle":
        env["GRADLE_USER_HOME"] = str(_cache_directory("GRADLE_USER_HOME", original, scratch / "gradle"))
    else:
        env["MAVEN_USER_HOME"] = str(_cache_directory("TESTREPAIR_MAVEN_WRAPPER_HOME", original, scratch / "maven"))
    return env


def report_signatures(workspace: Path) -> dict[Path, tuple[int, int, int]]:
    """List conventional Maven/Gradle JUnit XML files at any depth, without following links."""
    results = {}
    if workspace.resolve() != workspace or is_link(workspace.lstat()):
        raise ValueError("The Java workspace path changed during the build.")
    pending = [workspace]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if is_link(info):
                    continue
                path = Path(entry.path)
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode) and entry.name.startswith("TEST-") and entry.name.endswith(".xml"):
                    results[path] = (info.st_ino, info.st_mtime_ns, info.st_size)
    return results
