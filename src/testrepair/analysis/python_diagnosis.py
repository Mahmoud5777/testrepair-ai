"""Connect verified equality observations to documented behavior."""

import ast
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from .diagnostic_contract import BusinessCategory, Confidence
from .diagnostic_inputs import SavedInputs
from .failures import Failure
from .java_evidence import JavaObservation, java_case_identity
from .java_source import scalar
from .pytest_evidence import ObservedCall, Scalar, SourceExcerpt
from .python_comparison import COMPARISON_LIMITATIONS

_REQUIREMENT = re.compile(
    r"^`([^`]+)`\s+(?:must return|shall return|doit (?:retourner|renvoyer))\s+`([^`]+)`[.!]?$", re.I,
)
_COMPARISON_ONLY = "Le changement de résultat ne suffit pas à attribuer une régression à un commit."


@dataclass(frozen=True)
class Example:
    requirement: dict
    value: Scalar


@dataclass(frozen=True)
class BusinessAssessment:
    category: BusinessCategory
    reason: str
    evidence_ids: tuple[str, ...] = ()
    required_evidence_ids: tuple[str, ...] = ()
    requirement_ids: tuple[str, ...] = ()
    confidence: Confidence = "low"
    expected: str | None = None
    observed: str | None = None
    missing: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


def _literal(node: ast.AST) -> Scalar:
    if not (isinstance(node, ast.Constant) or (
        isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
        and isinstance(node.operand, ast.Constant)
    )):
        raise ValueError()
    value = ast.literal_eval(node)
    if not (
        value is None or type(value) is bool or (type(value) is str and len(value) <= 160)
        or (type(value) is int and -(2**63) <= value < 2**63)
        or (type(value) is float and math.isfinite(value))
    ):
        raise ValueError()
    return value


def _signature(symbol: str, args: list, kwargs: dict) -> tuple[str, str]:
    return symbol, json.dumps([args, kwargs], sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _equal(left: Scalar, right: Scalar) -> bool:
    return type(left) is type(right) and left == right


def _index_requirements(requirements: list[dict], *, java: bool = False) -> dict[tuple[str, str], list[Example]]:
    examples = defaultdict(list)
    for requirement in requirements:
        text = requirement["text"]
        try:
            if match := _REQUIREMENT.fullmatch(text):
                call = ast.parse(match[1], mode="eval").body
                value = scalar(match[2]) if java else _literal(ast.parse(match[2], mode="eval").body)
            else:
                expression = text.removesuffix(".")
                if not expression.startswith("`") or not expression.endswith("`") or expression.count("`") != 2:
                    continue
                equality = ast.parse(expression[1:-1], mode="eval").body
                if not (
                    isinstance(equality, ast.Compare) and len(equality.ops) == 1 and isinstance(equality.ops[0], ast.Eq)
                ):
                    continue
                call, value = equality.left, _literal(equality.comparators[0])
            if not isinstance(call, ast.Call) or any(item.arg is None for item in call.keywords):
                continue
            target = call.func
            names = []
            while isinstance(target, ast.Attribute):
                names.append(target.attr)
                target = target.value
            if not isinstance(target, ast.Name) or not names:
                continue
            symbol = ".".join([target.id, *reversed(names)])
            args = [_literal(arg) for arg in call.args]
            kwargs = {item.arg: _literal(item.value) for item in call.keywords}
            examples[_signature(symbol, args, kwargs)].append(Example(requirement, value))
        except (ValueError, SyntaxError, TypeError, RecursionError):
            continue
    return examples


def _fact(evidence: list[dict], kind: str, detail: str, *, artifact_id: str | None = None, **data) -> str:
    identifier = f"e{len(evidence) + 1}"
    evidence.append({"id": identifier, "kind": kind, "detail": detail, "file": None, "line": None,
                     "artifact_id": artifact_id} | data)
    return identifier


def _excerpt_fact(evidence: list[dict], excerpt: SourceExcerpt, artifact_id: str, framework: str = "pytest") -> str:
    return _fact(evidence, "code_excerpt", f"Extrait capturé pour l’exécution {framework}.", artifact_id=artifact_id,
                 file=excerpt.file, line=excerpt.line, role=excerpt.role, start_line=excerpt.start_line,
                 end_line=excerpt.start_line + len(excerpt.lines) - 1, lines=excerpt.lines)


def _requirements_fact(evidence: list[dict], example: Example, artifact_id: str, state: str) -> str:
    item = example.requirement
    return _fact(evidence, "requirement", item["text"], artifact_id=artifact_id, file=item["relative_path"],
                 line=item["start_line"], end_line=item["end_line"], requirement_id=item["id"], state=state)


def _comparison_fact(evidence: list[dict], observation: dict, comparison: dict) -> None:
    evidence.append({
        "id": observation["id"], "kind": "base_head_test_results",
        "detail": "Résultats du même test conservés avec les deux états Git observés.", "file": None, "line": None,
        "artifact_id": comparison["head"]["inputs_artifact_id"],
        "base": comparison["base"] | {"test_result_id": observation["base_result_id"], "status": observation["base_status"]},
        "head": comparison["head"] | {"test_result_id": observation["head_result_id"], "status": observation["head_status"]},
    })


def _overlaps(hunk: dict, side: str, requirement: dict) -> bool:
    start, count = hunk[f"{side}_start"], hunk[f"{side}_count"]
    return count > 0 and start <= requirement["end_line"] and requirement["start_line"] < start + count


class EqualityDiagnosisEngine:
    def __init__(self, inputs: SavedInputs | None, execution: dict, requirements: dict, comparison: dict) -> None:
        self.inputs = inputs
        self.comparison = comparison
        self.transitions = {item["head_result_id"]: item for item in comparison.get("observations", [])}
        self.requirements = requirements
        self.java = execution.get("framework") == "junit"
        self.framework = "JUnit" if self.java else "pytest"
        self.current = _index_requirements(requirements["items"], java=self.java)
        delta = comparison.get("requirements_changes")
        if delta is not None:
            added = {item["id"] for item in delta["added"]}
            old = [item for item in requirements["items"] if item["id"] not in added] + delta["removed"]
        else:
            old = []
        self.prior = _index_requirements(old, java=self.java)
        self.removed = {item["id"] for item in delta["removed"]} if delta is not None else set()
        self.cases = {item["id"]: item for item in execution["test_cases"]}
        self.identity = java_case_identity if self.java else lambda case: (case["name"], case["classname"])
        result_counts = Counter(map(self.identity, self.cases.values()))
        observed = inputs.data if inputs is not None else None
        if self.java:
            observations = observed.java.observations if observed and observed.java else []
            observation_key = lambda item: (item.classname, item.name, item.module, item.report_kind, item.task)
        else:
            observations = (observed.pytest_observations or []) if observed is not None else []
            observation_key = lambda item: (item.name, item.classname)
        observed_counts = Counter(map(observation_key, observations))
        self.observations = {
            key: item for item in observations if result_counts[(key := observation_key(item))] == observed_counts[key] == 1
        }

    def _related_diff(self, *files: str) -> list[dict]:
        if self.inputs is None:
            return []
        prefix = self.inputs.data.repository_subdirectory
        repo_paths = {f"{prefix}/{file}" if prefix not in {None, "", "."} else file for file in files}
        diff = self.comparison.get("diff")
        observed = self.inputs.data
        if diff is None and self.java and observed.diff and observed.diff.status == "available":
            diff = asdict(observed.diff)
        return [
            change for change in (diff or {}).get("changed_files", [])
            if change["path"] in repo_paths or change["old_path"] in repo_paths
        ]

    def assess(self, failure: Failure, evidence: list[dict]) -> BusinessAssessment:
        result = self.cases.get(failure.result_id)
        observation = self.observations.get(self.identity(result)) if result else None
        transition = self.transitions.get(failure.result_id)
        limitations = []
        if transition is None:
            limitations.append(COMPARISON_LIMITATIONS[self.comparison["reason"]]
                               if self.comparison["status"] == "unavailable"
                               else "Aucune comparaison vérifiée n’est disponible pour ce test.")
        if self.requirements["status"] != "available":
            limitations.append("Aucune exigence métier exploitable dans la documentation capturée.")
        if result is not None and failure.stack_trace:
            _fact(evidence, "recorded_traceback", f"Trace enregistrée pour le résultat {self.framework}.",
                  test_result_id=result["id"], traceback=failure.stack_trace[-4000:])
        call = (
            observation.call if observation and (self.java or observation.phase == "call") and result and result["status"] == "failed"
            else None
        )
        if observation and self.inputs:
            if isinstance(observation, JavaObservation):
                _fact(evidence, "junit_observation", "Ligne JUnit reliée à la méthode déclarée.",
                      artifact_id=self.inputs.artifact_id, file=observation.test.file, line=observation.test.line,
                      test_result_id=result["id"], method=observation.method, signature=observation.signature,
                      annotations=observation.annotations, assertion_api=observation.assertion_api, assertion=observation.assertion)
                excerpts = [observation.test]
            else:
                excerpts = observation.excerpts
            for excerpt in excerpts:
                if call is None or excerpt not in (call.test, call.source):
                    _excerpt_fact(evidence, excerpt, self.inputs.artifact_id, self.framework)
        if call is None:
            if transition:
                _comparison_fact(evidence, transition, self.comparison)
            return BusinessAssessment(
                "uncertain", "Aucune observation ne relie l’échec à un appel et à une valeur attendue vérifiables.",
                (transition["id"],) if transition else (), missing=(
                    "Assertion et résultat observé permettant d’identifier le comportement attendu.",
                ), limitations=tuple(limitations),
            )
        return self._assess_call(call, evidence, transition, result["id"], tuple(limitations))

    def _assess_call(
        self, call: ObservedCall, evidence: list[dict], transition: dict | None,
        result_id: int, limitations: tuple[str, ...],
    ) -> BusinessAssessment:
        artifact_id = self.inputs.artifact_id
        test_fact = _excerpt_fact(evidence, call.test, artifact_id, self.framework)
        source_fact = _excerpt_fact(evidence, call.source, artifact_id, self.framework)
        call_fact = _fact(evidence, "assertion_observation", f"Valeurs vérifiées sur l’échec d’assertion {self.framework}.",
                          artifact_id=artifact_id, file=call.test.file, line=call.test.line, symbol=call.symbol,
                          test_result_id=result_id, args=call.args, kwargs=call.kwargs,
                          expected_by_test=call.expected, actual=call.actual)
        key = _signature(call.symbol, call.args, call.kwargs)
        current = self.current.get(key, [])
        expected_values = {_signature("", [item.value], {}) for item in current}
        observed = f"{call.symbol} a renvoyé {call.actual!r}. Le test attendait {call.expected!r}."
        required = [call_fact, source_fact]
        all_ids = [test_fact, *required]
        requirement_ids = []
        expected = None
        category = "uncertain"
        missing = ("Résultat attendu pour cet appel et ses arguments dans une exigence applicable.",)
        reason = "Aucun exemple documenté ne correspond à l’appel et aux arguments observés."
        diff_paths = [call.test.file, call.source.file]
        if len(expected_values) > 1:
            reason = "Les exigences capturées donnent des résultats contradictoires pour le même appel."
            missing = ("Exigence applicable et prioritaire parmi les exigences contradictoires.",)
            all_ids.extend(_requirements_fact(evidence, item, artifact_id, "head") for item in current)
            requirement_ids.extend(item.requirement["id"] for item in current)
        elif current:
            rule = current[0]
            requirement_ids.append(rule.requirement["id"])
            expected = f"L’exigence spécifie {rule.value!r} pour l’appel observé."
            requirement_fact = _requirements_fact(evidence, rule, artifact_id, "head")
            required.append(requirement_fact)
            all_ids.append(requirement_fact)
            diff_paths.append(rule.requirement["relative_path"])
            if _equal(call.expected, rule.value) and not _equal(call.actual, rule.value):
                category, missing = "bug_probable", ()
                reason = "L’assertion correspond à l’exigence applicable. Le résultat observé la contredit."
            elif _equal(call.actual, rule.value):
                prior = self._replaced_requirement(key, rule, call, transition)
                if prior:
                    requirement_ids.append(prior.requirement["id"])
                    prior_fact = _requirements_fact(
                        evidence, prior, self.comparison["base"]["inputs_artifact_id"], "base",
                    )
                    required.append(prior_fact)
                    all_ids.append(prior_fact)
                    category, missing = "test_obsolete", ()
                    reason = (
                        "L’assertion correspond à l’ancienne exigence et ce test réussissait en base. "
                        "L’exigence modifiée dans Git prévoit la valeur renvoyée en head."
                    )
                else:
                    reason = "Le résultat satisfait l’exigence actuelle. L’origine de l’attente différente reste inconnue."
                    missing = ("Exigence antérieure et résultats Git permettant de dater le changement attendu.",)
            else:
                reason = "L’attente du test et le résultat observé diffèrent tous deux de l’exemple documenté."
                missing = ("Test de référence validant l’exigence sur cet appel.",)
        changes = self._related_diff(*diff_paths)
        if changes and transition:
            locations = [
                change | {"hunks": [{key: value for key, value in hunk.items() if key != "lines"}
                                    for hunk in change["hunks"]]}
                for change in changes
            ]
            diff_fact = _fact(evidence, "commit_diff", "Hunks Git des fichiers liés au test et à l’exigence.",
                              artifact_id=artifact_id, base_ref=self.comparison["base"]["commit"],
                              head_ref=self.comparison["head"]["commit"], changes=locations)
            all_ids.append(diff_fact)
            if category == "test_obsolete":
                required.append(diff_fact)
        elif changes and self.java:
            diff = self.inputs.data.diff
            all_ids.append(_fact(evidence, "commit_diff", "Fichiers liés dans le diff Git enregistré.",
                                 artifact_id=artifact_id, base_ref=diff.base_ref, head_ref=diff.head_ref, changes=changes))
        if transition:
            _comparison_fact(evidence, transition, self.comparison)
            all_ids.append(transition["id"])
        elif category == "bug_probable":
            limitations = (*limitations, _COMPARISON_ONLY)
        return BusinessAssessment(
            category, reason, tuple(all_ids), tuple(required) if category != "uncertain" else (),
            tuple(requirement_ids),
            "medium" if transition and category != "uncertain" else "low", expected, observed, missing, limitations,
        )

    def _replaced_requirement(self, key: tuple[str, str], current: Example, call: ObservedCall, transition: dict | None):
        if not transition or (transition["base_status"], transition["head_status"]) != ("passed", "failed"):
            return None
        previous = self.prior.get(key, [])
        if not previous or any(not _equal(item.value, call.expected) for item in previous):
            return None
        for old in previous:
            before, after = old.requirement, current.requirement
            if (
                before["id"] not in self.removed or before["relative_path"] != after["relative_path"]
                or before["section"] != after["section"]
            ):
                continue
            if any(
                _overlaps(hunk, "old", before) and _overlaps(hunk, "new", after)
                for change in self._related_diff(after["relative_path"]) for hunk in change["hunks"]
            ):
                return old
        return None


PythonDiagnosisEngine = EqualityDiagnosisEngine
