"""Run pytest in the target interpreter and capture bounded execution observations."""

import ast
import io
import json
import math
import os
import sys
import tokenize
import types
from hashlib import sha256
from pathlib import Path

import pytest


def _scalar(value):
    kind = type(value)
    return (
        value is None or kind is bool or (kind is str and len(value) <= 160)
        or (kind is int and -(2**63) <= value < 2**63)
        or (kind is float and math.isfinite(value))
    )


def _literal(node):
    if not (isinstance(node, ast.Constant) or (
        isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
        and isinstance(node.operand, ast.Constant)
    )):
        raise ValueError()
    value = ast.literal_eval(node)
    if not _scalar(value):
        raise ValueError()
    return value


def _symbol(node, frame):
    if isinstance(node, ast.Name):
        local = frame.f_locals
        return local[node.id] if node.id in local else frame.f_globals.get(node.id)
    if isinstance(node, ast.Attribute):
        module = _symbol(node.value, frame)
        if type(module) is types.ModuleType:
            return vars(module).get(node.attr)
    return None


class EvidenceRecorder:
    def __init__(self, root):
        self.root = root
        self.prefix = None
        self.comparisons = []
        self.observations = []

    def document(self, filename):
        try:
            path = Path(filename)
            if not path.is_absolute():
                path = self.root / path
            resolved = path.resolve(strict=True)
            relative = resolved.relative_to(self.root)
            if (
                path != resolved or path.suffix != ".py" or not path.is_file()
                or any(part.startswith(".") or part.lower() in {
                    "venv", "env", "site-packages", "node_modules", "credentials", "secrets",
                } for part in relative.parts)
            ):
                return None
            with path.open("rb") as stream:
                body = stream.read(128 * 1024 + 1)
            if len(body) > 128 * 1024:
                return None
            encoding, _ = tokenize.detect_encoding(io.BytesIO(body).readline)
            source = body.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
            return relative.as_posix(), source, sha256(body).hexdigest()
        except (OSError, RuntimeError, ValueError, SyntaxError, LookupError):
            return None

    @staticmethod
    def excerpt(document, line, role):
        if document is None:
            return None
        file, body, digest = document
        lines = body.split("\n")
        if not lines[-1]:
            lines.pop()
        if not 1 <= line <= len(lines):
            return None
        start = max(1, line - 2)
        return {
            "file": file, "role": role, "line": line, "start_line": start,
            "lines": [text if len(text) <= 400 else "[OMITTED]" for text in lines[start - 1:line + 4]],
            "sha256": digest,
        }

    def assertion(self, entry, document, location):
        if len(self.comparisons) != 1:
            return None
        left, right = self.comparisons[0]
        try:
            tree = ast.parse(document[1])
            assertions = [
                node.test for node in ast.walk(tree) if isinstance(node, ast.Assert) and node.lineno == location["line"]
            ]
            if len(assertions) != 1 or not isinstance(expression := assertions[0], ast.Compare):
                return None
            if len(expression.ops) != 1 or not isinstance(expression.ops[0], ast.Eq):
                return None
            first, second = expression.left, expression.comparators[0]
            if isinstance(first, ast.Call):
                call, literal, actual, expected = first, second, left, right
            elif isinstance(second, ast.Call):
                call, literal, actual, expected = second, first, right, left
            else:
                return None
            value = _literal(literal)
            if type(value) is not type(expected) or value != expected or actual == expected:
                return None
            if len(call.args) > 10 or len(call.keywords) > 10 or any(item.arg is None for item in call.keywords):
                return None
            args = [_literal(arg) for arg in call.args]
            kwargs = {item.arg: _literal(item.value) for item in call.keywords}
            function = _symbol(call.func, entry.frame)
            if type(function) is not types.FunctionType or not isinstance(function.__module__, str):
                return None
            symbol = function.__module__ + "." + function.__qualname__
            if not all(part.isidentifier() for part in symbol.split(".")):
                return None
            code = function.__code__
            source_document = self.document(code.co_filename)
            if source_document is None:
                return None
            definitions = [
                node for node in ast.walk(ast.parse(source_document[1]))
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function.__name__
                and min([node.lineno, *[item.lineno for item in node.decorator_list]]) == code.co_firstlineno
            ]
            if len(definitions) != 1:
                return None
            source = self.excerpt(source_document, definitions[0].lineno, "source")
            if source is None:
                return None
            return {
                "symbol": symbol, "args": args, "kwargs": kwargs, "expected": expected, "actual": actual,
                "test": location, "source": source,
            }
        except (OSError, TypeError, ValueError, SyntaxError, RecursionError):
            return None

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_call(self, item):
        self.comparisons.clear()

    def pytest_configure(self, config):
        self.prefix = config.getoption("junitprefix", None)

    def pytest_assertrepr_compare(self, op, left, right):
        if len(self.comparisons) < 2:
            value = (left, right) if op == "==" and _scalar(left) and _scalar(right) else None
            self.comparisons.append(value)

    def pytest_exception_interact(self, node, call, report):
        if not isinstance(report, pytest.TestReport) or not report.failed or call.excinfo is None:
            return
        if len(self.observations) >= 48:
            return
        try:
            self.record_failure(node, call, report)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            # Evidence collection is optional for pytest versions or reports with other layouts.
            return

    def record_failure(self, node, call, report):
        path, bracket, parameter = report.nodeid.partition("[")
        names = path.split("::")
        if len(names) < 2:
            return
        module = names[0][:-3] if names[0].endswith(".py") else names[0]
        classname = ".".join([module.replace("/", "."), *names[1:-1]])
        if self.prefix:
            classname = self.prefix + "." + classname
        excerpts = []
        observed = None
        for index, entry in enumerate(reversed(call.excinfo.traceback[-12:])):
            document = self.document(entry.path)
            role = "test" if document and document[0] == node.path.relative_to(self.root).as_posix() else "source"
            location = self.excerpt(document, entry.lineno + 1, role)
            if location is None or location in excerpts:
                continue
            excerpts.append(location)
            if (
                index == 0 and role == "test" and report.when == "call"
                and type(call.excinfo.value) is AssertionError and len(self.comparisons) == 1
                and self.comparisons[0] is not None
            ):
                observed = self.assertion(entry, document, location)
            if len(excerpts) >= 5:
                break
        self.observations.append({
            "node_id": report.nodeid, "classname": classname, "name": names[-1] + bracket + parameter,
            "phase": report.when, "excerpts": excerpts, "call": observed,
        })


class CollectionReport:
    def __init__(self, evidence=None):
        self.collected = None
        self.errors = {}
        self.exceptions = {}
        self.evidence = evidence

    def pytest_collection_finish(self, session):
        self.collected = len(session.items)

    def pytest_collectreport(self, report):
        if report.failed:
            crash = getattr(report.longrepr, "reprcrash", None)
            trace = report.longreprtext
            self.errors[report.nodeid] = {
                "name": report.nodeid or "<collection>",
                "error": (str(crash.message) if crash else trace)[:8192],
                "stack_trace": trace[:65536],
            }

    def pytest_exception_interact(self, node, call, report):
        if not isinstance(report, pytest.CollectReport) or call.excinfo is None:
            return
        exception = call.excinfo.value
        error_type = type(exception).__name__
        for _ in range(8):
            if isinstance(exception, ImportError):
                error_type = type(exception).__name__
                break
            exception = exception.__cause__ or exception.__context__
            if exception is None:
                break
        self.exceptions[report.nodeid] = error_type

    def write(self, path):
        errors = [
            dict(error, exception_type=self.exceptions.get(node))
            for node, error in self.errors.items()
        ]
        data = {"collected": self.collected, "errors": errors}
        if self.evidence is not None:
            data["observations"] = self.evidence.observations
        path.write_text(json.dumps(data), encoding="utf-8")


def main():
    report = Path(sys.argv[1])
    args = sys.argv[2:]
    capture = args[:1] == ["--capture-diagnostic-evidence"]
    evidence = EvidenceRecorder(Path.cwd().resolve()) if capture else None
    recorder = CollectionReport(evidence)
    plugins = [recorder]
    if evidence is not None:
        args = args[1:]
        plugins.append(evidence)
    # Match the project import behavior of python -m pytest after importing pytest itself.
    sys.path.insert(0, os.getcwd())
    try:
        return int(pytest.main(args, plugins=plugins))
    finally:
        recorder.write(report)


if __name__ == "__main__":
    sys.exit(main())
