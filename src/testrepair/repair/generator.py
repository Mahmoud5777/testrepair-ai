"""Use persisted diagnosis and execution evidence to propose a small Python edit."""

import ast
import json
import os
import re
import stat
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testrepair.ai.provider import AIProvider, ProviderError
from testrepair.analysis.diagnostic_contract import DiagnosticContractV1, DiagnosticVerification, ExaminedState
from testrepair.analysis.diagnostic_inputs import SavedInputs
from testrepair.analysis.java_evidence import JavaCall, java_case_identity
from testrepair.analysis.pytest_evidence import ObservedCall, Scalar, SourceExcerpt
from testrepair.analysis.requirements import sensitive_text
from testrepair.pipeline.patch_guard import MAX_PATCH_BYTES, PatchError, canonical_diff
from testrepair.pipeline.workspace import is_link, workspace_identity
from testrepair.redaction import SecretRedactor

from .java_patch import literal_java_repair

_MAX_FILE = 128 * 1024
_CONFIG = {"conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py"}
_PRIVATE = re.compile(r"(?:^|[_. -])(?:config(?:uration)?|settings|secrets?|credentials?|passwd|passwords?)(?:[_. -]|$)", re.I)
_WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])", re.I)


class Abstain(ValueError):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code


class PatchTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    analysis_id: str
    execution_id: int
    diagnosis_id: str
    patch_type: Literal["source_patch", "test_patch"]
    node_id: str
    test_result_id: int | None = None
    call: ObservedCall | JavaCall
    snapshot_sha256: str
    evidence_ids: list[str]
    requirement_ids: list[str]
    expected_behavior: str
    java_module: str | None = None
    java_integration: bool = False

    @property
    def is_java(self) -> bool:
        return isinstance(self.call, JavaCall)

    @property
    def excerpt(self) -> SourceExcerpt:
        return self.call.source if self.patch_type == "source_patch" else self.call.test

    @property
    def new_value(self) -> Scalar:
        return self.call.expected if self.patch_type == "source_patch" else self.call.actual


@dataclass(frozen=True)
class PythonFile:
    text: str
    original_sha256: str
    newline: str
    mode: int

    def encode(self, text: str) -> bytes:
        return text.replace("\n", self.newline).encode("utf-8")


@dataclass(frozen=True)
class Candidate:
    diff: str
    explanation: str
    generation: dict


class _ProviderProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    diff: str = Field(min_length=1, max_length=MAX_PATCH_BYTES)
    explanation: str = Field(min_length=1, max_length=1200)


def diagnose_selection(analysis: dict, diagnosis_id: str | None) -> tuple[dict, dict | None]:
    framework = {"python": "pytest", "java": "junit"}.get(analysis["project"]["language"])
    if analysis["origin"] != "external" or framework is None:
        raise ValueError("Repair is available for recorded external pytest and JUnit projects.")
    heads = {item["id"] for item in analysis["test_executions"] if item["phase"] == "head" and item["framework"] == framework}
    reports = [report for report in analysis["failure_reports"] if report["execution"]["id"] in heads]
    if diagnosis_id:
        for report in reports:
            for diagnosis in report["diagnostics"]:
                if diagnosis["diagnostic_id"] == diagnosis_id:
                    return report, diagnosis
        raise ValueError("No saved head diagnosis with this identifier.")
    if not reports:
        raise ValueError("Run diagnose on a saved external test execution first.")
    report = max(reports, key=lambda item: item["execution"]["id"])
    diagnoses = report["diagnostics"]
    actionable = [
        item for item in diagnoses if item.get("contract", {}).get("business_category") in {"bug_probable", "test_obsolete"}
    ]
    if len(actionable) > 1:
        raise ValueError("Multiple repairs are possible. Select --diagnosis-id from the saved report.")
    return report, (actionable or diagnoses or [None])[0]


def target_from_diagnosis(
    analysis: dict, execution: dict, report: dict, diagnosis: dict | None, inputs: SavedInputs | None,
) -> PatchTarget:
    if diagnosis is None:
        raise Abstain("no_failures", "Aucun échec enregistré ne nécessite de correctif.")
    contract = diagnosis.get("contract") or {}
    status = contract.get("technical_status")
    if status in {"environment_error", "timeout", "cancelled"}:
        actions = {
            "missing_dependency": "Installer la dépendance manquante dans l’environnement du projet.",
            "pytest_missing": "Installer pytest dans l’interpréteur prévu pour le projet.",
            "invalid_interpreter": "Sélectionner un interpréteur Python utilisable.",
            "incompatible_python": "Sélectionner une version de Python compatible avec le projet.",
        }
        kind = report.get("environment", {}).get("error_kind")
        if execution["framework"] == "junit":
            raise Abstain(status, "Consulter le rapport de build Java, corriger l’environnement puis relancer les tests.")
        action = actions.get(kind, "Consulter l’erreur d’exécution et rétablir l’environnement pytest.")
        raise Abstain(status, action + " Relancer ensuite pytest et le diagnostic.")
    category = contract.get("business_category")
    if category not in {"bug_probable", "test_obsolete"}:
        missing = contract.get("missing_information") or []
        detail = " ".join(item for item in missing if isinstance(item, str))
        raise Abstain("uncertain", detail or "Le diagnostic ne relie pas l’échec à une exigence vérifiable.")
    if inputs is None or inputs.data.workspace_mode != "copy" or not inputs.data.snapshot_sha256:
        raise Abstain("snapshot_unavailable", "Enregistrer une nouvelle exécution en mode copie puis la diagnostiquer.")
    data = inputs.data
    result_id = contract.get("examined_state", {}).get("test_result_id")
    case = next((item for item in execution["test_cases"] if item["id"] == result_id and item["status"] == "failed"), None)
    if data.java is not None:
        observations = [item for item in data.java.observations if case and
                        (item.classname, item.name, item.module, item.report_kind, item.task) == java_case_identity(case)]
    else:
        observations = [
            item for item in data.pytest_observations or ()
            if case and (item.name, item.classname) == (case["name"], case["classname"]) and item.phase == "call"
        ]
    if len(observations) != 1 or observations[0].call is None:
        raise Abstain("missing_assertion", "L’assertion observée ou son lien au résultat individuel est indisponible.")
    observation = observations[0]
    call = observation.call
    test_dirs = analysis["options"].get("project", {}).get("test_directories", [])
    if category == "bug_probable" and (
        call.source.file == call.test.file or any(
            directory not in {"", "."} and call.source.file.startswith(directory.rstrip("/") + "/")
            for directory in test_dirs
        )
    ):
        raise Abstain("source_in_tests", "La source observée se trouve dans la portée des tests.")
    facts = {item["id"]: item for item in diagnosis["evidence"]}
    requirements = {item.id for item in data.requirements.items} if data.requirements else set()
    base = report.get("comparison", {}).get("requirements_changes") or {}
    prior_ids = {item["id"] for item in base.get("removed", [])}
    verified = DiagnosticVerification(
        ExaminedState(analysis_id=analysis["id"], execution_id=execution["id"], phase="head", commit=data.commit,
                      working_tree_status=data.working_tree_status, workspace_mode="copy", test_result_id=case["id"]),
        "failed", frozenset(facts), frozenset(requirements | prior_ids),
    )
    try:
        parsed = DiagnosticContractV1.model_validate_json(json.dumps(contract), context=verified)
    except (ValidationError, ValueError):
        raise Abstain("invalid_diagnosis", "Le diagnostic enregistré ne correspond pas aux preuves de l’exécution.") from None
    cited = [facts[key] for key in parsed.evidence_ids]
    matching_assertion = any(
        item["kind"] == "assertion_observation" and item.get("artifact_id") == inputs.artifact_id
        and item.get("test_result_id") == case["id"] and item.get("symbol") == call.symbol
        for item in cited
    )
    documented_change = category != "test_obsolete" or (
        bool(prior_ids.intersection(parsed.requirement_ids))
        and any(item["kind"] == "base_head_test_results" and item["base"]["status"] == "passed" for item in cited)
        and any(item["kind"] == "commit_diff" for item in cited)
    )
    if not (matching_assertion and requirements.intersection(parsed.requirement_ids) and documented_change
            and parsed.expected_behavior and call.test.sha256 and call.source.sha256):
        raise Abstain("missing_evidence", "Les preuves du diagnostic ne permettent pas de vérifier un changement ciblé.")
    module = None
    integration = False
    if data.java is not None:
        node_id = f"{observation.classname}#{observation.method}"
        module = observation.module if observation.module != "." else None
        integration = observation.report_kind == "failsafe" or observation.task == "integrationTest"
    else:
        _, separator, selector = observation.node_id.partition("::")
        if not separator or not selector or any(ord(char) < 32 for char in selector):
            raise Abstain("missing_test_selector", "Le test ciblé ne possède pas de sélecteur pytest vérifiable.")
        node_id = f"{call.test.file}::{selector}"
    return PatchTarget(
        analysis_id=analysis["id"], execution_id=execution["id"], diagnosis_id=diagnosis["diagnostic_id"],
        patch_type="source_patch" if category == "bug_probable" else "test_patch",
        node_id=node_id, test_result_id=case["id"], call=call, snapshot_sha256=data.snapshot_sha256,
        evidence_ids=list(parsed.evidence_ids), requirement_ids=list(parsed.requirement_ids),
        expected_behavior=parsed.expected_behavior, java_module=module, java_integration=integration,
    )


def editable_path(root: Path, relative: str, *, extension: str = ".py") -> Path:
    path = PurePosixPath(relative)
    if extension not in {".py", ".java"} or path.is_absolute() or path.as_posix() != relative or path.suffix != extension or any(
        part.startswith(".") or part.endswith((" ", ".")) or any(ord(char) < 32 or char in ':\\<>"|?*' for char in part)
        or _WINDOWS_DEVICE.fullmatch(part.partition(".")[0])
        for part in path.parts
    ):
        raise PatchError("Unauthorized source path in proposal.")
    if path.name.casefold() in _CONFIG or any(_PRIVATE.search(part) for part in path.parts):
        raise PatchError("Protected source or configuration file.")
    current = root
    workspace_identity(current)
    for part in path.parts[:-1]:
        current /= part
        workspace_identity(current)
    target = current / path.name
    info = target.lstat()
    if is_link(info) or target.resolve() != target or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PatchError("The edit target must be an unlinked regular file in the workspace.")
    return target


def read_editable_file(root: Path, relative: str, *, extension: str = ".py") -> PythonFile:
    path = editable_path(root, relative, extension=extension)
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        current = path.lstat()
        if (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino) or is_link(current):
            raise PatchError("The edit target changed identity.")
        data = stream.read(_MAX_FILE + 1)
    if len(data) > _MAX_FILE or data.startswith(b"\xef\xbb\xbf"):
        raise PatchError("The edit target exceeds the supported size or uses a UTF-8 BOM.")
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        raise PatchError("The edit target must be UTF-8.") from None
    normalized = text.replace("\r\n", "\n")
    if "\r" in normalized or ("\r\n" in text and "\n" in text.replace("\r\n", "")):
        raise PatchError("The edit target must use consistent line endings.")
    return PythonFile(normalized, sha256(data).hexdigest(), "\r\n" if "\r\n" in text else "\n",
                      stat.S_IMODE(info.st_mode))


read_python_file = read_editable_file


def syntax(text: str) -> ast.Module:
    try:
        tree = ast.parse(text)
        compile(tree, "<repair candidate>", "exec")
        return tree
    except (ValueError, SyntaxError, RecursionError):
        raise PatchError("Invalid Python syntax.") from None


def scoped_function(tree: ast.Module, line: int) -> ast.FunctionDef | ast.AsyncFunctionDef:
    functions = [node for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == line]
    if len(functions) != 1:
        raise PatchError("The recorded source function is no longer identifiable.")
    return functions[0]


def _replace_literal(text: str, node: ast.AST | None, old: Scalar, new: Scalar) -> str | None:
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, RecursionError):
        return None
    if type(value) is not type(old) or value != old or node.lineno != node.end_lineno:
        return None
    lines = text.split("\n")
    line = lines[node.lineno - 1].encode("utf-8")
    lines[node.lineno - 1] = (line[:node.col_offset] + repr(new).encode("utf-8") + line[node.end_col_offset:]).decode("utf-8")
    return "\n".join(lines)


def literal_repair(target: PatchTarget, source: PythonFile) -> str | None:
    tree = syntax(source.text)
    line = target.excerpt.line
    if target.patch_type == "source_patch":
        function = scoped_function(tree, line)
        returns = [node for node in ast.walk(function) if isinstance(node, ast.Return)]
        if len(returns) == 1 and returns[0] in function.body:
            return _replace_literal(source.text, returns[0].value, target.call.actual, target.new_value)
        return None
    assertions = [node.test for node in ast.walk(tree) if isinstance(node, ast.Assert) and node.lineno == line]
    if len(assertions) == 1 and isinstance(expr := assertions[0], ast.Compare) and len(expr.ops) == 1 and isinstance(expr.ops[0], ast.Eq):
        left, right = expr.left, expr.comparators[0]
        if isinstance(left, ast.Call):
            return _replace_literal(source.text, right, target.call.expected, target.new_value)
        if isinstance(right, ast.Call):
            return _replace_literal(source.text, left, target.call.expected, target.new_value)
    return None


def propose(target: PatchTarget, source: PythonFile, redact: SecretRedactor, provider: AIProvider | None = None) -> Candidate:
    if source.original_sha256 != target.excerpt.sha256:
        raise Abstain("stale", "Le fichier diffère de la version observée pendant pytest.")
    if target.is_java:
        replacement = literal_java_repair(target, source)
        if replacement is None or replacement == source.text:
            raise Abstain("unsupported_edit", "Le littéral Java vérifié est indisponible dans la portée de l’échec.")
        return Candidate(canonical_diff({target.excerpt.file: (source.text, replacement)}),
                         "Remplacer la valeur littérale selon l’exigence vérifiée.", {"method": "literal_java_ast", "version": "1"})
    if provider is None:
        replacement = literal_repair(target, source)
        if replacement is None or replacement == source.text:
            raise Abstain("unsupported_edit", "Le moteur local n’a pas trouvé de remplacement littéral justifié dans la portée.")
        diff = canonical_diff({target.excerpt.file: (source.text, replacement)})
        explanation = (
            "Corriger la valeur retournée par la fonction relevée pour respecter l’exigence."
            if target.patch_type == "source_patch"
            else "Actualiser uniquement la valeur attendue dans l’assertion selon l’évolution documentée."
        )
        return Candidate(diff, explanation, {"method": "literal_ast", "version": "1"})
    if any(sensitive_text(line, redact) for line in source.text.split("\n")) or "PRIVATE KEY-----" in source.text:
        raise Abstain("sensitive_context", "Le fichier contient du contenu sensible et ne peut pas être transmis au proposeur.")
    prompt = json.dumps({
        "instruction": "Propose one unified diff for the indicated file and scope. Preserve unrelated code. Return JSON with diff and explanation.",
        "file": target.excerpt.file, "line": target.excerpt.line, "type": target.patch_type,
        "expected": target.expected_behavior, "source": source.text,
    }, ensure_ascii=True)
    if sensitive_text(prompt, redact):
        raise Abstain("sensitive_context", "Le contexte du proposeur contient des données sensibles.")
    started = perf_counter()
    try:
        response = provider.generate(prompt, timeout=45)
        if response.invalid_reason or len(response.raw_text.encode("utf-8")) > MAX_PATCH_BYTES * 2:
            raise ValueError()
        proposal = _ProviderProposal.model_validate_json(response.raw_text)
    except (ProviderError, OSError, ValueError, ValidationError):
        raise Abstain("provider_failed", "Le proposeur n’a pas retourné de proposition exploitable.") from None
    return Candidate(proposal.diff, redact.text(proposal.explanation), {
        "method": "provider", "provider": redact.text(getattr(provider, "provider_name", type(provider).__name__)),
        "requested_model": redact.text(provider.model_id), "served_model": redact.optional(response.served_model_id),
        "duration_seconds": perf_counter() - started,
    })
