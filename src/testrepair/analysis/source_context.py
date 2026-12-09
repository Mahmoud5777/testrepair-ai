"""Bounded, read-only source inspection for known pytest frames and test imports."""

import ast
from dataclasses import dataclass
from pathlib import Path

from .failures import Evidence, Failure
from .project_detector import project_directory

_FILE_LIMIT = 128 * 1024
_DOCUMENT_LIMIT = 32
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_PRIVATE_DIRS = {"venv", "env", "site-packages", "node_modules", "credentials", "secrets"}


@dataclass(frozen=True)
class Location:
    file: str
    line: int | None = None


@dataclass(frozen=True)
class SourceContext:
    test: Location | None
    source: Location | None
    source_from_trace: bool
    evidence: tuple[Evidence, ...]
    signals: tuple[str, ...]


class ProjectSource:
    def __init__(self, analysis: dict, phase: str, *, readable: bool = True) -> None:
        try:
            self.root = project_directory(analysis["project"]["local_path"])
        except ValueError:
            self.root = None
        self.snapshot = ("before" if phase == "base" else "after") if analysis["origin"] == "benchmark" else None
        options = analysis["options"].get("project", {})
        workspace = analysis["options"].get("execution", {}).get("workspace", {}).get("path")
        self.workspace = Path(workspace) if isinstance(workspace, str) and Path(workspace).is_absolute() else None
        self.source_dir = options.get("source_directory") or "."
        self.test_dirs = {str(item).replace("\\", "/").strip("/") for item in options.get("test_directories", [])}
        self.readable = readable
        self.parsed: dict[str, ast.Module | None] = {}

    def address(self, raw: str) -> str | None:
        if self.root is None or len(raw) > 8192:
            return None
        raw = raw.strip().replace("\\", "/")
        if raw.startswith("<workspace>/"):
            raw = raw[len("<workspace>/"):]
        try:
            path = self.root / raw
            if self.workspace is not None and path.is_relative_to(self.workspace):
                path = self.root / path.relative_to(self.workspace)
            logical = path.relative_to(self.root)
            if (
                path.suffix != ".py" or not logical.parts
                or any(part.startswith(".") or part.lower() in _PRIVATE_DIRS for part in logical.parts)
                or not path.resolve().is_relative_to(self.root)
            ):
                return None
            return logical.as_posix()
        except (OSError, RuntimeError, ValueError):
            return None

    def _file(self, logical: str) -> Path | None:
        if self.root is None or self.address(logical) is None:
            return None
        base = self.root
        if self.snapshot is not None and not logical.startswith("tests/"):
            base = base / self.snapshot
        target = base / logical
        try:
            resolved = target.resolve()
            if resolved.is_relative_to(self.root) and resolved.is_relative_to(base) and resolved.is_file():
                return resolved
        except (OSError, RuntimeError, ValueError):
            pass
        return None

    def exists(self, logical: str) -> bool:
        return self._file(logical) is not None

    def is_test(self, logical: str) -> bool:
        path = Path(logical)
        return (
            path.name == "conftest.py" or path.name.startswith("test_") or path.name.endswith("_test.py")
            or path.parts[0] in {"tests", "test"}
            or any(directory not in {"", "."} and logical.startswith(f"{directory}/") for directory in self.test_dirs)
        )

    def _tree(self, logical: str) -> ast.Module | None:
        if logical in self.parsed:
            return self.parsed[logical]
        if not self.readable or len(self.parsed) >= _DOCUMENT_LIMIT:
            return None
        self.parsed[logical] = None
        path = self._file(logical)
        if path is None:
            return None
        try:
            with path.open("rb") as stream:
                body = stream.read(_FILE_LIMIT + 1)
            if len(body) <= _FILE_LIMIT:
                self.parsed[logical] = ast.parse(body, filename=logical)
        except (OSError, SyntaxError, ValueError, RecursionError):
            pass
        return self.parsed[logical]

    @staticmethod
    def _scope(tree: ast.Module, location: Location, name: str | None = None) -> ast.AST | None:
        candidates = [node for node in ast.walk(tree) if isinstance(node, _SCOPES)]
        if location.line:
            scoped = [node for node in candidates if node.lineno <= location.line <= node.end_lineno]
            if scoped:
                return min(scoped, key=lambda node: (node.end_lineno - node.lineno, -node.lineno))
        matching = [node for node in candidates if node.name == name]
        return matching[0] if len(matching) == 1 else None

    def _test_file(self, failure: Failure) -> str | None:
        hint = failure.file_hint or (failure.test_name or "").split("::", 1)[0]
        if filename := self.address(hint):
            return filename
        if failure.classname:
            components = failure.classname.split(".")
            if all(part.isidentifier() for part in components):
                while components:
                    filename = "/".join(components) + ".py"
                    if self.is_test(filename) and self.exists(filename):
                        return filename
                    components.pop()
        return None

    def _module_file(self, module: str) -> str | None:
        if not module or not all(part.isidentifier() for part in module.split(".")):
            return None
        module = module.replace(".", "/")
        for prefix in dict.fromkeys((self.source_dir, ".")):
            for suffix in (f"{module}.py", f"{module}/__init__.py"):
                candidate = self.address((Path(prefix) / suffix).as_posix())
                if candidate and self.exists(candidate):
                    return candidate
        return None

    def _related_calls(self, tree: ast.Module, scope: ast.AST, test: Location) -> list[Location]:
        imports = {}
        for node in [*tree.body, *ast.walk(scope)]:
            if isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
                imports.update({alias.asname or alias.name: (node.module, alias.name) for alias in node.names})
            elif isinstance(node, ast.Import):
                imports.update({alias.asname or alias.name: (alias.name, None) for alias in node.names})
        calls = [node for node in ast.walk(scope) if isinstance(node, ast.Call)][:96]
        if test.line:
            calls.sort(key=lambda node: not (node.lineno <= test.line <= node.end_lineno))
        locations = []
        for node in calls:
            function = node.func
            if isinstance(function, ast.Name):
                location = imports.get(function.id)
            elif isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name):
                location = imports.get(function.value.id)
                if location and location[1] is None:
                    location = (location[0], function.attr)
            else:
                location = None
            if not location:
                continue
            module, symbol = location
            file = self._module_file(module)
            if file is None or self.is_test(file):
                continue
            tree = self._tree(file)
            definitions = [item for item in tree.body if isinstance(item, _SCOPES) and item.name == symbol] if tree else []
            source = Location(file, definitions[0].lineno if len(definitions) == 1 else None)
            if source not in locations:
                locations.append(source)
        return locations

    def inspect(self, failure: Failure) -> SourceContext:
        frames = [
            Location(path, frame.line) for frame in failure.frames
            if (path := self.address(frame.path)) is not None and frame.line > 0
        ]
        test = next((frame for frame in frames if self.is_test(frame.file)), None)
        if test is None and (hint := self._test_file(failure)):
            test = Location(hint)
        source = next((frame for frame in reversed(frames) if not self.is_test(frame.file)), None)
        from_trace = source is not None
        evidence = []
        signals = []
        for kind, location in (("test_location", test), ("source_frame", source)):
            if location:
                evidence.append(Evidence(kind, "Emplacement indiqué par le test ou sa trace enregistrée.",
                                         location.file, location.line))
        if test and (tree := self._tree(test.file)):
            selector = (failure.test_name or "").rsplit("::", 1)[-1].split("[", 1)[0]
            scope = self._scope(tree, test, selector)
            if scope:
                if test.line is None:
                    test = Location(test.file, scope.lineno)
                assertions = [node for node in ast.walk(scope) if isinstance(node, ast.Assert)]
                relevant = [node for node in assertions if test.line and node.lineno <= test.line <= node.end_lineno]
                if relevant:
                    assertion = relevant[0]
                    evidence.append(Evidence("assertion", "Assertion repérée dans le code lu pendant le diagnostic.",
                                             test.file, assertion.lineno))
                    signals.append("assertion")
                    if _literal_failure(assertion):
                        signals.append("literal_assertion_failure")
                        evidence.append(Evidence("literal_assertion", "L’assertion compare des littéraux dont le résultat est faux.",
                                                 test.file, assertion.lineno))
                calls = self._related_calls(tree, scope, test)
                for target in calls[:4]:
                    evidence.append(Evidence("static_call", "Un appel du test est relié statiquement à ce fichier par un import.",
                                             target.file, target.line))
                if len(calls) == 1 and source is None:
                    source = calls[0]
                    signals.append("static_source_candidate")

        if source and (tree := self._tree(source.file)):
            if scope := self._scope(tree, source):
                signals.append("source_scope")
                evidence.append(Evidence("source_scope", f"Portée relevée par lecture AST : {scope.name}.",
                                         source.file, scope.lineno))
            if source.line and any(_literal_type_conflict(node, source.line) for node in ast.walk(tree)):
                signals.append("literal_type_conflict")
                evidence.append(Evidence("static_type_conflict", "Addition de littéraux de types incompatibles sur cette ligne.",
                                         source.file, source.line))
        for location in dict.fromkeys(item for item in (test, source) if item is not None):
            if not self.exists(location.file):
                signals.append("missing_source")
                evidence.append(Evidence("source_unavailable", "Fichier enregistré absent ou inaccessible dans le projet courant.",
                                         location.file, location.line))
        return SourceContext(test, source, from_trace, tuple(evidence), tuple(dict.fromkeys(signals)))


def _literal_failure(assertion: ast.Assert) -> bool:
    expression = assertion.test
    if isinstance(expression, ast.Constant):
        return expression.value is False
    if (
        isinstance(expression, ast.Compare) and len(expression.ops) == 1
        and isinstance(expression.left, ast.Constant) and isinstance(expression.comparators[0], ast.Constant)
    ):
        left, right = expression.left.value, expression.comparators[0].value
        if isinstance(expression.ops[0], ast.Eq):
            return left != right
        if isinstance(expression.ops[0], ast.NotEq):
            return left == right
    return False


def _literal_type_conflict(node: ast.AST, line: int) -> bool:
    return (
        isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and node.lineno <= line <= node.end_lineno
        and isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant)
        and {type(node.left.value), type(node.right.value)} in ({str, int}, {str, float}, {str, bytes})
    )
