"""Read Java project descriptors without evaluating build scripts."""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from testrepair.pipeline.workspace import is_link

BUILD_FILES = {
    "maven": ("pom.xml",),
    "gradle": ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts"),
}
WRAPPERS = {"maven": ("mvnw", "mvnw.cmd"), "gradle": ("gradlew", "gradlew.bat")}
_MODULE_LIMIT = 128
_LIMIT = 256 * 1024
_VERSION = re.compile(r"(?:1\.)?[0-9]{1,3}")
_MODULE_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class JavaProject:
    status: str
    build_tools: list[str]
    wrappers: list[str]
    multi_module: bool
    modules: list[str]
    java_version: str | None
    spring_boot: bool
    junit5: bool
    integration_tests: bool
    source_directories: list[str]
    test_directories: list[str]


def local_path(root: Path, name: str) -> Path | None:
    path = root / name
    try:
        return path if path.resolve(strict=True) == path and not is_link(path.lstat()) else None
    except (OSError, ValueError, RuntimeError):
        return None


def descriptors(root: Path) -> dict[str, list[str]]:
    return {
        tool: found for tool, names in BUILD_FILES.items()
        if (found := [name for name in names if (file := local_path(root, name)) and file.is_file()])
    }


def java_markers(root: Path) -> bool:
    return any(local_path(root, name) for names in WRAPPERS.values() for name in names) or any(
        local_path(root, name) for name in ("src/main/java", "src/test/java")
    )


def _read(path: Path) -> str:
    with path.open("rb") as stream:
        data = stream.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("Java descriptor exceeds the inspection limit.")
    return data.decode("utf-8-sig")


def _pom(path: Path) -> ElementTree.Element:
    text = _read(path)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise ValueError("Unsupported XML declaration.")
    tree = ElementTree.fromstring(text)
    for element in tree.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    if tree.tag != "project":
        raise ValueError("Expected a Maven project descriptor.")
    return tree


def _module(name: str, parent: str = "") -> str | None:
    parts = name.split("/")
    if not all(_MODULE_PART.fullmatch(part) for part in parts):
        return None
    return (PurePosixPath(parent) / name).as_posix()


def _maven(root: Path, warnings: list[str]) -> tuple[list[str], list[str], bool]:
    pending = [""]
    visited = set()
    modules, fragments = [], []
    valid = True
    while pending and len(visited) < _MODULE_LIMIT:
        directory = pending.pop(0)
        if directory in visited:
            continue
        visited.add(directory)
        path = local_path(root, (PurePosixPath(directory) / "pom.xml").as_posix())
        try:
            if path is None:
                raise ValueError("Missing module descriptor.")
            tree = _pom(path)
        except (OSError, ValueError, ElementTree.ParseError):
            warnings.append("Could not read the Maven descriptor at " + (directory or ".") + ".")
            valid = False
            continue
        if directory:
            modules.append(directory)
        properties = tree.find("properties")
        if properties is not None:
            for tag in ("maven.compiler.release", "java.version", "maven.compiler.source", "maven.compiler.target"):
                value = (properties.findtext(tag) or "").strip()
                if _VERSION.fullmatch(value):
                    fragments.append(f"version={value}")
                    break
        for element in tree.findall(".//dependency") + tree.findall(".//plugin") + tree.findall("parent"):
            group = (element.findtext("groupId") or "").strip()
            artifact = (element.findtext("artifactId") or "").strip()
            if group == "org.springframework.boot":
                fragments.append("spring_boot")
                if artifact.endswith("-test"):
                    fragments.append("junit5")
            if group == "org.junit.jupiter":
                fragments.append("junit5")
            if artifact == "maven-failsafe-plugin" and element.findall("./executions/execution/goals/goal"):
                fragments.append("integration")
            for field in ("release", "source", "target"):
                value = (element.findtext(f"./configuration/{field}") or "").strip()
                if artifact == "maven-compiler-plugin" and _VERSION.fullmatch(value):
                    fragments.append(f"version={value}")
                    break
        for element in tree.findall("./modules/module"):
            if module := _module((element.text or "").strip(), directory):
                if module not in visited and module not in pending and len(pending) < _MODULE_LIMIT:
                    pending.append(module)
            else:
                warnings.append("A Maven module has an unsupported relative path.")
    if pending:
        warnings.append("The Maven module inspection limit was reached.")
    return modules, fragments, valid


def _gradle(root: Path, files: list[str], warnings: list[str]) -> tuple[list[str], list[str], bool]:
    scripts = {}
    for file in files:
        try:
            scripts[file] = _read(root / file)
        except (OSError, ValueError):
            warnings.append(f"Could not read {file}.")
    modules = []
    for file, script in scripts.items():
        if not file.startswith("settings."):
            continue
        for declaration in re.findall(r"(?m)^\s*include\s*(?:\(([^)]*)\)|([^\r\n]+))", script):
            values = declaration[0] or declaration[1]
            for name in re.findall(r"""['"](:?[A-Za-z0-9_.:-]+)['"]""", values):
                module = _module(name.lstrip(":").replace(":", "/"))
                if module and module not in modules and len(modules) < _MODULE_LIMIT:
                    modules.append(module)
        if re.search(r"\b(includeBuild|projectDir)\b", script):
            warnings.append("Gradle composite builds or custom project directories may have incomplete static metadata.")
    for module in modules:
        for descriptor in BUILD_FILES["gradle"][2:]:
            if path := local_path(root, f"{module}/{descriptor}"):
                try:
                    scripts[f"{module}/{descriptor}"] = _read(path)
                except (OSError, ValueError):
                    warnings.append(f"Could not read {module}/{descriptor}.")
    fragments = []
    for script in scripts.values():
        if re.search(r"org\.junit\.jupiter|useJUnitPlatform\s*\(", script):
            fragments.append("junit5")
        if "org.springframework.boot" in script:
            fragments.append("spring_boot")
        if re.search(r"""(?:\btask\s+integrationTest\b|\bintegrationTest\s*\{|['"]integrationTest['"])""", script):
            fragments.append("integration")
        match = re.search(r"JavaLanguageVersion\.of\(\s*([0-9]{1,3})\s*\)|JavaVersion\.VERSION_(?:1_)?([0-9]{1,3})", script)
        if match:
            fragments.append("version=" + (match[1] or match[2]))
    return modules, fragments, bool(scripts)


def java_project(root: Path, found: dict[str, list[str]], selected: str | None, warnings: list[str]) -> JavaProject:
    wrappers = [name for names in WRAPPERS.values() for name in names if (path := local_path(root, name)) and path.is_file()]
    if selected == "maven":
        modules, fragments, valid = _maven(root, warnings)
    elif selected == "gradle":
        modules, fragments, valid = _gradle(root, found[selected], warnings)
    else:
        modules, fragments, valid = [], [], False
    ambiguous = selected is None and len(found) > 1
    status = "ambiguous" if ambiguous else "ready" if valid else "incomplete"
    if ambiguous:
        warnings.append("Multiple Java build tools detected. Use --build-tool to select one explicitly.")
    elif not valid:
        warnings.append("The Java project has no usable build descriptor.")
    versions = {fragment.removeprefix("version=") for fragment in fragments if fragment.startswith("version=")}
    if len(versions) > 1:
        warnings.append("Different Java versions are documented across the build descriptors.")
    layouts = [
        [relative for base in ("", *modules) if (relative := (PurePosixPath(base) / layout).as_posix())
         and (path := local_path(root, relative)) and path.is_dir()]
        for layout in ("src/main/java", "src/test/java")
    ]
    return JavaProject(
        status, list(found), wrappers, bool(modules), modules, next(iter(versions)) if len(versions) == 1 else None,
        "spring_boot" in fragments, "junit5" in fragments, "integration" in fragments, *layouts,
    )
