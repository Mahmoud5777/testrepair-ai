"""Validate a unified diff and check edited tests before re-execution."""

import ast
import re
import subprocess
from collections import Counter
from pathlib import Path

from .git_diff import git_environment

MAX_PATCH_BYTES = 65536
HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@.*")
METADATA = re.compile(r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100644)?")
BLOCKED = {"skip", "skipif", "xfail", "importorskip", "usefixtures", "filterwarnings"}
SAFE_CALLS = {"range", "len", "set", "list", "tuple", "dict", "sorted", "isinstance"}


class PatchError(ValueError):
    """A submitted diff is outside the supported test changes."""


def _check_paths(patch: str, allowed: frozenset[str]) -> set[str]:
    targets: set[str] = set()
    # Git checks hunk applicability. Track counts here so hunk text cannot
    # be interpreted as a file header or as Git metadata.
    lines = iter(patch.split("\n"))
    line = next(lines, "")
    while line:
        git_header = None
        if line.startswith("diff --git "):
            git_header = line
            line = next(lines, "")
            if METADATA.fullmatch(line):
                line = next(lines, "")
        if not line.startswith("--- a/"):
            raise PatchError("Expected an existing file in a unified diff")
        target = line.removeprefix("--- a/")
        if target not in allowed or target in targets:
            raise PatchError(f"Path is not an authorized test file: {target!r}")
        if git_header and git_header != f"diff --git a/{target} b/{target}":
            raise PatchError("The Git header must match the test path")
        if next(lines, "") != f"+++ b/{target}":
            raise PatchError("Renaming, adding and deleting files is prohibited")
        targets.add(target)
        line = next(lines, "")
        if not HUNK.fullmatch(line):
            raise PatchError("Expected a unified diff hunk")
        while match := HUNK.fullmatch(line):
            before = int(match[1]) if match[1] is not None else 1
            after = int(match[2]) if match[2] is not None else 1
            while before or after:
                line = next(lines, "")
                marker = line[:1]
                if marker == "\\" and line == "\\ No newline at end of file":
                    continue
                if marker not in {" ", "-", "+"}:
                    raise PatchError("Malformed diff hunk")
                before -= marker != "+"
                after -= marker != "-"
                if before < 0 or after < 0:
                    raise PatchError("Malformed diff hunk size")
            line = next(lines, "")
            if line == "\\ No newline at end of file":
                line = next(lines, "")
    if not targets or any(line for line in lines):
        raise PatchError("Expected only test updates in a unified diff")
    return targets


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _checks(tree: ast.Module) -> Counter:
    return Counter(
        (function.name, type(node).__name__)
        for function in ast.walk(tree)
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
        for node in ast.walk(function)
        if isinstance(node, ast.Assert) or
        isinstance(node, ast.Call) and ast.unparse(node.func) == "pytest.raises"
    )


def _shape(node: ast.AST) -> tuple:
    """Preserve block structure, definitions, decorators and assignment targets."""
    fixed = {"args", "decorator_list", "name", "target", "targets"}
    fields = []
    for field, value in ast.iter_fields(node):
        if field in fixed:
            items = value if isinstance(value, list) else [value]
            fields.append(tuple(ast.dump(item) if isinstance(item, ast.AST) else item for item in items))
        elif isinstance(value, list):
            fields.append(tuple(
                _shape(item) for item in value
                if isinstance(item, (ast.stmt, ast.ExceptHandler, ast.match_case))
            ))
    # Imports may migrate between modules or between import styles.
    kind = ast.Import if isinstance(node, ast.ImportFrom) else type(node)
    if kind is ast.Import:
        return (kind,)
    return kind, tuple(fields)


def _obvious_tautology(node: ast.AST) -> bool:
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        return ast.dump(node.left) == ast.dump(node.comparators[0])
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return any(isinstance(part, ast.Constant) and bool(part.value) for part in node.values)
    return False


def _source_names(workspace: Path) -> tuple[set[str], set[str]]:
    modules = set()
    symbols = set()
    for path in workspace.rglob("*.py"):
        relative = path.relative_to(workspace)
        if relative.parts[0] == "tests":
            continue
        parts = relative.with_suffix("").parts
        module = parts[:-1] if parts[-1] == "__init__" else parts
        modules.add(".".join(module))
        if len(module) > 1 and module[0] == "src":
            modules.add(".".join(module[1:]))
        with path.open(encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        symbols.update(
            node.name for node in ast.walk(tree)
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and not node.name.startswith("_")
        )
    return modules, symbols


def _check_edit(old: str, new: str, modules: set[str], symbols: set[str]) -> None:
    try:
        before = ast.parse(old)
        after = ast.parse(new)
        compile(after, "<patched test>", "exec")
    except SyntaxError as exc:
        raise PatchError(f"Invalid Python syntax: {exc.msg}") from exc
    if _shape(after) != _shape(before) or _checks(after) != _checks(before):
        raise PatchError("The patch must preserve test functions, checks and statement structure")

    previous_imports = {
        ast.dump(node) for node in ast.walk(before)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    }
    previous_calls = {ast.unparse(node.func) for node in ast.walk(before) if isinstance(node, ast.Call)}
    previous_private = Counter(
        ast.dump(node) for node in ast.walk(before)
        if isinstance(node, ast.Attribute) and node.attr.startswith("_")
    )
    current_private = Counter(
        ast.dump(node) for node in ast.walk(after)
        if isinstance(node, ast.Attribute) and node.attr.startswith("_")
    )
    if current_private - previous_private:
        raise PatchError("New private attribute access is prohibited")
    for node in ast.walk(after):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and ast.dump(node) not in previous_imports:
            approved = modules | {"pytest"}
            imports = [item.name for item in node.names] if isinstance(node, ast.Import) else [node.module]
            if any(name not in approved for name in imports) or (
                isinstance(node, ast.ImportFrom)
                and (node.level or any(item.name == "*" for item in node.names))
            ):
                raise PatchError("New imports must reference pytest or a scenario module")
        if _name(node) in BLOCKED:
            raise PatchError("Skipping or marking tests as expected failures is prohibited")
        if isinstance(node, ast.Call) and ast.unparse(node.func) not in previous_calls:
            name = _name(node.func)
            if name not in symbols | SAFE_CALLS or name.startswith("_"):
                raise PatchError(f"New call is outside the supported test changes: {ast.unparse(node.func)}")
        if isinstance(node, ast.Assert):
            test = node.test
            if (
                all(not isinstance(item, (ast.Name, ast.Call, ast.Attribute)) for item in ast.walk(test))
                or any(_obvious_tautology(item) for item in ast.walk(test))
            ):
                raise PatchError("An assertion must check a result")


def apply_test_patch(patch: str, workspace: Path, allowed: frozenset[str]) -> None:
    patch = patch.replace("\r\n", "\n")
    payload = patch.encode("utf-8")
    if len(payload) > MAX_PATCH_BYTES or "\r" in patch or "\x00" in patch:
        raise PatchError("Invalid or oversized patch")
    targets = _check_paths(patch, allowed)
    originals = {path: (workspace / path).read_text(encoding="utf-8") for path in targets}
    for args in (["--check"], []):
        result = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", *args, "-"],
            cwd=workspace, input=payload, capture_output=True,
            env=git_environment(), timeout=10,
        )
        if result.returncode:
            raise PatchError(result.stderr.decode("utf-8", errors="replace").strip())
    modules, symbols = _source_names(workspace)
    for path, old in originals.items():
        new = (workspace / path).read_text(encoding="utf-8")
        _check_edit(old, new, modules, symbols)
