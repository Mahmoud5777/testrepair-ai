"""Verify that a proposed edit stays within its recorded diagnosis."""

import ast
from collections import Counter
from dataclasses import dataclass

from testrepair.analysis.java_source import java_tree
from testrepair.analysis.requirements import sensitive_text
from testrepair.pipeline.patch_guard import MAX_PATCH_BYTES, PatchError, canonical_diff, strict_patch_edits
from testrepair.redaction import SecretRedactor

from .generator import PatchTarget, PythonFile, literal_repair, scoped_function, syntax
from .java_patch import literal_java_repair

_CHECKS = ("secrets", "paths_and_diff", "syntax", "test_disabling", "assertions", "scope", "semantic_risk")
_DISABLING = {"skip", "skipif", "xfail", "importorskip", "skipTest", "expectedFailure", "__test__", "pytestmark"}
_FORBIDDEN = (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)


@dataclass(frozen=True)
class GuardedPatch:
    diff: str | None
    updated: str | None
    checks: list[dict[str, str]]


def _named(tree: ast.Module, names: set[str]) -> Counter[str]:
    return Counter(
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(tree)
        if (isinstance(node, ast.Name) and node.id in names) or (isinstance(node, ast.Attribute) and node.attr in names)
    )


def _assertions(tree: ast.Module) -> Counter[str]:
    return Counter(ast.dump(node) for node in ast.walk(tree)
                   if isinstance(node, ast.Assert) or
                   isinstance(node, ast.Call) and ast.unparse(node.func) == "pytest.raises")


def _source_scope(before: ast.Module, after: ast.Module, old_text: str, new_text: str, line: int) -> ast.FunctionDef | ast.AsyncFunctionDef:
    old = scoped_function(before, line)
    new = scoped_function(after, line)
    prefix, suffix = old_text.split("\n")[:old.lineno - 1], old_text.split("\n")[old.end_lineno:]
    new_lines = new_text.split("\n")
    if new_lines[:len(prefix)] != prefix or (suffix and new_lines[-len(suffix):] != suffix):
        raise PatchError("The text changes outside the diagnosed function.")
    if ast.get_docstring(old) != ast.get_docstring(new):
        raise PatchError("The source patch changes the function documentation.")
    old_body, new_body = old.body, new.body
    old.body, new.body = [], []
    try:
        if ast.dump(before) != ast.dump(after):
            raise PatchError("The patch changes the public interface or code outside the function.")
    finally:
        old.body, new.body = old_body, new_body

    def effects(node: ast.AST) -> Counter[str]:
        items = []
        for item in ast.walk(node):
            if isinstance(item, _FORBIDDEN) or isinstance(item, ast.Attribute) and item.attr.startswith("__"):
                items.append(ast.dump(item))
            elif isinstance(item, ast.Call):
                items.append(ast.dump(item.func))
        return Counter(items)

    if effects(new) - effects(old):
        raise PatchError("New calls, imports, global writes or reflective access are outside the supported change.")
    return old


def _sensitive(diff: str, redact: SecretRedactor) -> bool:
    return "PRIVATE KEY-----" in diff or sensitive_text(diff, redact) or any(
        sensitive_text(line[1:], redact) for line in diff.split("\n") if line.startswith(("+", "-", " "))
    )


def verify_patch(target: PatchTarget, source: PythonFile, candidate: str, redact: SecretRedactor) -> GuardedPatch:
    checks = []

    def record(code: str, status: str, detail: str) -> None:
        checks.append({"code": code, "status": status, "detail": detail})

    def reject(code: str, detail: str) -> GuardedPatch:
        record(code, "rejected", detail)
        recorded = {item["code"] for item in checks}
        for remaining in _CHECKS:
            if remaining not in recorded:
                record(remaining, "not_run", "A prior control rejected the proposal.")
        return GuardedPatch(None, None, checks)

    path = target.excerpt.file
    if len(candidate) > MAX_PATCH_BYTES or _sensitive(candidate, redact):
        return reject("secrets", "The diff exceeds the size limit or contains sensitive text.")
    try:
        edits = strict_patch_edits(candidate, {path: source.text})
        old, new = edits[path]
        effective = canonical_diff(edits)
        if new == old or len(effective.encode("utf-8")) > MAX_PATCH_BYTES:
            raise PatchError("The result is empty or oversized.")
    except (KeyError, UnicodeError, PatchError):
        return reject("paths_and_diff", "Use a numbered diff of the existing diagnosis file. Protected paths, additions, deletions and renames are refused.")
    if _sensitive(effective, redact):
        return reject("secrets", "The canonical diff contains sensitive text.")
    record("secrets", "passed", "No recognized secret in the exported diff.")
    record("paths_and_diff", "passed", "The numbered diff modifies the single existing diagnosis file.")
    if target.is_java:
        try:
            java_tree(new.encode("utf-8"))
            expected = literal_java_repair(target, source)
        except (ImportError, ValueError):
            return reject("syntax", "Java syntax could not be verified with Tree-sitter.")
        record("syntax", "passed", "Tree-sitter accepted the complete Java source.")
        if new != expected:
            return reject("assertions" if target.patch_type == "test_patch" else "scope",
                          "The Java diff must change exactly the literal selected by the recorded evidence.")
        record("test_disabling", "passed", "The literal-only edit preserves annotations, test declarations, and control flow.")
        record("assertions", "passed", "The call, checks, operands outside the expected literal, and assertion operator are preserved.")
        record("scope", "passed", "Only the evidenced literal changes. Other statements, files and build descriptors are preserved.")
        record("semantic_risk", "passed", "The replacement matches the observed and documented behavior.")
        return GuardedPatch(effective, new, checks)
    try:
        before, after = syntax(old), syntax(new)
    except PatchError:
        return reject("syntax", "The proposed Python file cannot be compiled.")
    record("syntax", "passed", "The proposed AST compiles.")
    if _named(after, _DISABLING) - _named(before, _DISABLING):
        return reject("test_disabling", "The edit adds a skip, expected failure or test-discovery override.")
    record("test_disabling", "passed", "No test-disabling construct was added.")
    literal = literal_repair(target, source)
    if target.patch_type == "test_patch":
        if new != literal:
            return reject("assertions", "An obsolete test may change only the documented scalar in the recorded assertion.")
        record("assertions", "passed", "The assertion, operator, tested call and other checks are preserved.")
        record("scope", "passed", "Only the old expected value changes.")
        record("semantic_risk", "passed", "The replacement matches the documented head behavior.")
    else:
        if _assertions(before) != _assertions(after):
            return reject("assertions", "The source patch changes or removes checks.")
        record("assertions", "passed", "The source edit preserves existing assertions.")
        try:
            function = _source_scope(before, after, old, new, target.excerpt.line)
        except PatchError as exc:
            return reject("scope", str(exc))
        record("scope", "passed", "Only the body of the diagnosed source function changes.")
        has_arguments = bool(function.args.args or function.args.posonlyargs or function.args.kwonlyargs
                             or function.args.vararg or function.args.kwarg)
        if new != literal or has_arguments:
            record("semantic_risk", "manual_review", "Review the behavior for other calls and inputs to this function.")
        else:
            record("semantic_risk", "passed", "The narrow edit replaces the observed literal return value.")
    return GuardedPatch(effective, new, checks)
