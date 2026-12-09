"""Validate and apply test-only unified diffs to an isolated workspace."""

import ast
import re
import subprocess
from collections import Counter
from collections.abc import Callable, Mapping
from difflib import unified_diff
from io import StringIO
from pathlib import Path

from .git_diff import git_environment
from .languages import PYTHON, TestLanguage

MAX_PATCH_BYTES = 65536
NUMBERED_HUNK_REQUIRED = "Expected a numbered unified diff hunk"
HUNK = re.compile(r"@@ -([0-9]{1,9})(?:,([0-9]{1,9}))? \+([0-9]{1,9})(?:,([0-9]{1,9}))? @@.*")
METADATA = re.compile(r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100644)?")
NO_NEWLINE = "\\ No newline at end of file"
BLOCKED = {"skip", "skipif", "xfail", "importorskip", "usefixtures", "filterwarnings"}
SAFE_CALLS = {"range", "len", "set", "list", "tuple", "dict", "sorted", "isinstance"}


class PatchError(ValueError):
    """A submitted diff is outside the supported test changes."""


def _file_header(
    lines: list[str], cursor: int, allowed: frozenset[str], valid_path: Callable[[str], bool],
) -> tuple[str, int]:
    git_header = None
    if lines[cursor].startswith("diff --git "):
        git_header = lines[cursor]
        cursor += 1
        if cursor < len(lines) and METADATA.fullmatch(lines[cursor]):
            cursor += 1
    if cursor + 1 >= len(lines) or not lines[cursor].startswith("--- a/"):
        raise PatchError("Expected an existing file in a unified diff")
    target = lines[cursor].removeprefix("--- a/")
    if target not in allowed or not valid_path(target):
        raise PatchError(f"Path is not an authorized test file: {target!r}")
    if git_header and git_header != f"diff --git a/{target} b/{target}":
        raise PatchError("The Git header must match the test path")
    if lines[cursor + 1] != f"+++ b/{target}":
        raise PatchError("Renaming, adding and deleting files is prohibited")
    return target, cursor + 2


def _sides(body: list[str]) -> tuple[list[str], list[str]]:
    old_side, new_side = [], []
    previous = ""
    for line in body:
        if line == NO_NEWLINE and previous:
            if previous != "+":
                old_side[-1] = old_side[-1].removesuffix("\n")
            if previous != "-":
                new_side[-1] = new_side[-1].removesuffix("\n")
            previous = ""
            continue
        marker = line[:1]
        if marker not in {" ", "+", "-"}:
            raise PatchError("Malformed diff hunk")
        value = line[1:] + "\n"
        if marker != "+":
            old_side.append(value)
        if marker != "-":
            new_side.append(value)
        previous = marker
    if not old_side or old_side == new_side:
        raise PatchError("Expected a change with an old-side anchor")
    return old_side, new_side


def _anchor(
    original: list[str], old: list[str], header: re.Match | None, *,
    recover_hunks: bool, require_unique: bool = False,
) -> int:
    if header:
        start = int(header[1]) - 1
        if start < 0 or (int(header[3]) < 1 and header[4] != "0"):
            raise PatchError("Invalid numbered hunk")
        if not require_unique and original[start:start + len(old)] == old:
            return start
    if not recover_hunks:
        raise PatchError("Hunk context does not match the original lines at the declared position")
    positions = [
        pos for pos in range(len(original) - len(old) + 1)
        if original[pos] == old[0] and original[pos:pos + len(old)] == old
    ]
    if len(positions) != 1:
        raise PatchError("Cannot safely infer hunk location: old-side context is not unique or is absent")
    return positions[0]


def _read_edits(
    patch: str, allowed: frozenset[str], *, recover_hunks: bool,
    read_original: Callable[[str], str], valid_path: Callable[[str], bool],
) -> dict[str, tuple[str, str]]:
    lines = patch.rstrip("\n").split("\n")
    edits = {}
    cursor = 0
    while cursor < len(lines):
        target, cursor = _file_header(lines, cursor, allowed, valid_path)
        if target in edits:
            raise PatchError(f"Repeated file in patch: {target!r}")
        original_text = read_original(target)
        original = StringIO(original_text).readlines()
        updated: list[str] = []
        previous_end = 0
        previous_context_end = 0
        first_hunk = cursor
        while cursor < len(lines) and not lines[cursor].startswith(("--- a/", "diff --git ")):
            header = HUNK.fullmatch(lines[cursor])
            if not header and (not recover_hunks or lines[cursor] != "@@"):
                raise PatchError(NUMBERED_HUNK_REQUIRED)
            cursor += 1
            start = cursor
            while cursor < len(lines) and not lines[cursor].startswith(("@@", "--- a/", "diff --git ")):
                cursor += 1
            body = lines[start:cursor]
            old_side, new_side = _sides(body)
            omitted = 0
            if header:
                old_count, new_count = int(header[2] or "1"), int(header[4] or "1")
                omitted = old_count - len(old_side)
                if omitted != new_count - len(new_side) or omitted < 0 or (omitted and not recover_hunks):
                    raise PatchError("Malformed diff hunk size")
                if omitted and not (
                    any(line.startswith("-") for line in body)
                    and any(line.startswith("+") for line in body)
                ):
                    raise PatchError("Malformed diff hunk size: reconstruction requires a replacement")

            position = _anchor(
                original, old_side, header, recover_hunks=recover_hunks, require_unique=bool(omitted),
            )
            context_start, context_end = position, position + len(old_side)
            new_position = position + len(updated) - previous_end
            if header and not recover_hunks and int(header[3]) != new_position + (1 if new_count else 0):
                raise PatchError("Hunk does not match the declared new line position")
            if omitted:
                # A symmetric overcount can represent omitted context. Verify
                # its placement on both sides without adding any inferred edits.
                context_start = int(header[1]) - 1
                context_end = context_start + old_count
                leading = position - context_start
                if (
                    not 0 <= leading <= omitted or context_end > len(original)
                    or new_position != int(header[3]) - 1 + leading
                ):
                    raise PatchError("Malformed diff hunk size: inconsistent omitted context")
            if context_start < previous_context_end:
                raise PatchError("Hunks overlap or are out of order")
            updated += original[previous_end:position] + new_side
            previous_end = position + len(old_side)
            previous_context_end = context_end
        if cursor == first_hunk:
            raise PatchError("Expected a unified diff hunk")
        updated += original[previous_end:]
        if any(not line.endswith("\n") for line in updated[:-1]):
            raise PatchError("A no-newline marker can occur only at the end of a file")
        edits[target] = original_text, "".join(updated)
    return edits


def canonical_diff(edits: dict[str, tuple[str, str]]) -> str:
    parts = []
    for target, (old, new) in edits.items():
        for line in unified_diff(StringIO(old).readlines(), StringIO(new).readlines(),
                                 fromfile=f"a/{target}", tofile=f"b/{target}"):
            parts.append(line if line.endswith("\n") else f"{line}\n{NO_NEWLINE}\n")
    return "".join(parts)


def _normalized_patch(patch: str) -> str:
    patch = patch.replace("\r\n", "\n")
    if not patch or len(patch.encode("utf-8")) > MAX_PATCH_BYTES or "\r" in patch or "\x00" in patch:
        raise PatchError("Invalid or oversized patch")
    if re.search(r"^\*\*\* ", patch, re.MULTILINE):
        raise PatchError("Non-unified patch marker")
    return patch


def strict_patch_edits(patch: str, originals: Mapping[str, str]) -> dict[str, tuple[str, str]]:
    """Parse a numbered diff against an allowlist of already verified file contents."""
    return _read_edits(_normalized_patch(patch), frozenset(originals), recover_hunks=False,
                       read_original=originals.__getitem__, valid_path=originals.__contains__)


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


def _assertion_shape(value: ast.AST) -> tuple:
    # Field access may move from an attribute to a named key. Keep the
    # observed object, comparisons and boolean structure in either case.
    if isinstance(value, ast.Attribute) or (
        isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Constant)
        and isinstance(value.slice.value, str)
    ):
        return ("field", _assertion_shape(value.value))
    if isinstance(value, ast.Constant):
        return (ast.Constant, type(value.value))
    fields = []
    for _, item in ast.iter_fields(value):
        if isinstance(item, ast.AST):
            fields.append(_assertion_shape(item))
        elif isinstance(item, list):
            fields.append(tuple(_assertion_shape(part) if isinstance(part, ast.AST) else part for part in item))
        else:
            fields.append(item)
    return type(value), tuple(fields)


def _shape(node: ast.AST) -> tuple:
    """Preserve block structure, definitions, decorators and assignment targets."""
    if isinstance(node, ast.Assert):
        return ast.Assert, _assertion_shape(node.test)
    fixed = {"args", "decorator_list", "name", "target", "targets"}
    if isinstance(node, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.match_case)):
        fixed.update({"test", "pattern", "guard"})
    if isinstance(node, (ast.For, ast.AsyncFor)):
        calls = _assertion_shape(node.iter)
    elif isinstance(node, (ast.With, ast.AsyncWith)):
        calls = tuple(
            _assertion_shape(item.context_expr.func) if isinstance(item.context_expr, ast.Call)
            else _assertion_shape(item.context_expr)
            for item in node.items
        )
    elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.Expr)):
        value = node.value
        if value is not None:
            calls = tuple(
                _assertion_shape(call.func) for call in ast.walk(value)
                if isinstance(call, ast.Call)
            )
        else:
            calls = ()
    else:
        calls = ()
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
    return kind, calls, tuple(fields)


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


def apply_test_patch(
    patch: str, workspace: Path, allowed: frozenset[str], *, recover_hunks: bool = False,
    language: TestLanguage = PYTHON,
) -> str:
    """Apply a numbered diff. Manual archive replay may opt into hunk recovery."""
    workspace = workspace.resolve()

    def read_original(target: str) -> str:
        path = workspace / target
        if not path.is_file() or path.is_symlink() or path.resolve() != path:
            raise PatchError("Expected a regular test file inside the workspace")
        return path.read_bytes().decode("utf-8")

    edits = _read_edits(_normalized_patch(patch), allowed, recover_hunks=recover_hunks,
                        read_original=read_original, valid_path=language.valid_test_path)
    context = language.prepare_checks(workspace)
    for old, new in edits.values():
        if old == new:
            raise PatchError("A file must contain an actual change")
        language.check_edit(old, new, context)
    effective = canonical_diff(edits)
    payload = effective.encode("utf-8")
    if len(payload) > MAX_PATCH_BYTES:
        raise PatchError("Oversized canonical patch")
    command = ["git", "apply", "--whitespace=nowarn"]
    env = git_environment(workspace)

    def git_apply(*args: str) -> None:
        result = subprocess.run(
            [*command, *args, "-"], cwd=workspace, input=payload, capture_output=True,
            env=env, timeout=10,
        )
        if result.returncode:
            raise PatchError(result.stderr.decode("utf-8", errors="replace").strip())

    git_apply("--check")
    try:
        git_apply()
        for target, (_, new) in edits.items():
            if (workspace / target).read_bytes() != new.encode("utf-8"):
                raise PatchError("Git did not apply the exact validated changes")
    except (PatchError, OSError, subprocess.SubprocessError):
        for target, (old, _) in edits.items():
            (workspace / target).write_bytes(old.encode("utf-8"))
        raise
    return effective
