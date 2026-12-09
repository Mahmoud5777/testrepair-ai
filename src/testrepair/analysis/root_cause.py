"""Connect recorded pytest evidence to bounded static and Git observations."""

import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .failures import Evidence, Failure
from .git_analyzer import GitAnalyzer
from .source_context import Location, ProjectSource, SourceContext

_EXCEPTION_RULES = {
    "AttributeError": ("attribute_unavailable", "L’objet utilisé ne fournit pas l’attribut demandé."),
    "NameError": ("name_unavailable", "Un nom utilisé est indisponible dans la portée d’exécution."),
    "KeyError": ("key_unavailable", "La clé demandée est absente de la structure consultée."),
    "IndexError": ("index_out_of_range", "L’indice utilisé se trouve hors des limites de la séquence."),
    "ValueError": ("value_rejected", "Une valeur est rejetée par l’opération appelée."),
    "TypeError": ("type_incompatibility", "Un argument ou un opérande est incompatible avec l’opération appelée."),
    "ZeroDivisionError": ("zero_divisor", "Une opération utilise un diviseur nul."),
    "SyntaxError": ("invalid_syntax", "Le module ne peut pas être analysé par l’interpréteur sélectionné."),
    "IndentationError": ("invalid_syntax", "L’interpréteur rejette l’indentation du module."),
}
_TECHNICAL_RULES = {
    "TIMEOUT": ("deadline", "Le temps alloué à l’exécution pytest a été dépassé."),
    "INTERRUPTED": ("interruption", "L’exécution pytest a été interrompue."),
    "PYTHON_COMPATIBILITY": ("python_incompatible", "L’interpréteur choisi est incompatible avec l’environnement requis."),
    "CONFIGURATION_ERROR": ("configuration", "La configuration ou la sélection a empêché le déroulement normal de pytest."),
    "DEPENDENCY_ERROR": ("dependency_unavailable", "Un composant nécessaire est indisponible dans l’environnement sélectionné."),
    "ENVIRONMENT_ERROR": ("environment_unavailable", "L’environnement sélectionné n’a pas permis de terminer l’exécution."),
    "REPORT_ERROR": ("report_unavailable", "Le rapport de cette exécution est absent ou inexploitable."),
    "COLLECTION_ERROR": ("collection_failed", "pytest a rencontré une erreur au chargement ou à la collecte."),
}
_OPERAND_TYPES = re.compile(r"""unsupported operand type\(s\) for .{1,8}: ['"](\w+)['"] and ['"](\w+)['"]""")
_BUILTIN_TYPES = {"int", "float", "bool", "str", "bytes", "list", "tuple", "dict", "set", "NoneType"}


@dataclass(frozen=True)
class Hypothesis:
    code: str
    cause: str | None
    scope: str
    confidence: str
    evidence_kinds: tuple[str, ...]


@dataclass(frozen=True)
class Inference:
    affected: Location | None
    static: SourceContext
    categories: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    hypotheses: tuple[Hypothesis, ...]
    git_correlation: dict


def _hypotheses(failure: Failure, static: SourceContext, *, stale: bool) -> list[Hypothesis]:
    label = failure.error_type
    scope = "application" if static.source_from_trace else "uncertain"
    confidence = "low" if stale or "missing_source" in static.signals or not failure.frames else "medium"
    generic = Hypothesis("undetermined", None, "uncertain", "low", ("pytest_result",))
    exception = ("exception", "pytest_result", "source_frame", "static_type_conflict", "operand_types")
    if label in {"ModuleNotFoundError", "ImportError"}:
        missing = label == "ModuleNotFoundError"
        return [
            Hypothesis("module_unavailable" if missing else "import_rejected",
                       "Le module demandé est introuvable pendant l’import." if missing
                       else "Le chargement d’un module ou d’un symbole a échoué.",
                       "environment", "medium", (*exception, "runtime_environment")),
            Hypothesis("import_resolution", "Le chemin d’import ou la relation entre modules peut être en cause.",
                       "uncertain", "low", exception),
        ]
    if label in _TECHNICAL_RULES:
        code, cause = _TECHNICAL_RULES[label]
        source = "execution" if label in {"TIMEOUT", "INTERRUPTED", "REPORT_ERROR", "COLLECTION_ERROR"} else "environment"
        return [
            Hypothesis(code, cause, source, "high" if label == "TIMEOUT" else "medium",
                       ("execution_status", "pytest_result", "exception", "runtime_environment")),
            generic,
        ]
    if "FIXTURE_ERROR" in failure.categories:
        return [
            Hypothesis("fixture_failure", "La préparation ou le nettoyage via une fixture a échoué.",
                       "test", confidence, ("fixture_phase", "exception", "test_location", "pytest_result")),
            Hypothesis("fixture_dependency", "Un appel de la fixture vers une autre dépendance peut expliquer l’erreur.",
                       "uncertain", "low", exception),
        ]
    if "MOCK_ERROR" in failure.categories:
        return [
            Hypothesis("mock_expectation", "L’interaction observée ne correspond pas à l’attente du mock.",
                       "test", confidence, ("mock_observation", "exception", "test_location", "pytest_result")),
            Hypothesis("application_interaction", "Le chemin d’exécution applicatif peut expliquer l’interaction observée.",
                       "uncertain", "low", ("mock_observation", "pytest_result")),
        ]
    if label == "EXPECTED_EXCEPTION_NOT_RAISED":
        causes = [
            Hypothesis("expected_exception_absent", "L’appel exercé n’a pas levé l’exception attendue par le test.",
                       "uncertain", confidence, ("expected_exception", "test_location", "pytest_result")),
            Hypothesis("test_expectation", "L’exception exigée par le test mérite d’être vérifiée au regard du contrat.",
                       "test", "low", ("expected_exception", "test_location")),
        ]
        if static.source:
            causes.append(Hypothesis("application_behavior", "Le chemin applicatif peut expliquer l’absence d’exception.",
                                     "application", "low", ("static_call", "source_frame", "expected_exception")))
        return causes
    if label == "CUSTOM_EXCEPTION":
        return [
            Hypothesis("custom_exception", "Une exception spécifique a interrompu le scénario testé.",
                       scope, confidence, exception),
            Hypothesis("contract_or_input", "La condition de déclenchement et le cas d’entrée peuvent éclairer l’origine.",
                       "uncertain", "low", exception),
        ]
    if label == "AssertionError":
        if "literal_assertion_failure" in static.signals:
            return [
                Hypothesis("literal_expectation", "L’assertion du test compare des littéraux et son résultat est faux.",
                           "test", confidence, ("literal_assertion", "exception", "test_location")),
                generic,
            ]
        causes = [
            Hypothesis("observed_expectation_mismatch", "Le comportement observé diffère de l’attente exprimée par l’assertion.",
                       "uncertain", confidence, ("assertion", "exception", "test_location", "pytest_result")),
            Hypothesis("test_expectation", "L’attente du test mérite d’être vérifiée au regard du contrat attendu.",
                       "test", "low", ("assertion", "exception", "test_location")),
        ]
        if static.source:
            causes.append(Hypothesis("application_behavior", "Le comportement du code appelé peut expliquer l’écart observé.",
                                     "application", "low", ("static_call", "source_frame", "exception")))
        return causes
    if label in _EXCEPTION_RULES:
        code, cause = _EXCEPTION_RULES[label]
        return [
            Hypothesis(code, cause, scope, confidence, exception),
            Hypothesis("invalid_input_or_api", "L’appelant peut fournir une valeur ou utiliser une interface inattendue.",
                       "uncertain", "low", ("test_location", "static_call", "exception")),
        ]
    return [generic]


class RootCauseAnalyzer:
    def __init__(self, analysis: dict, execution: dict) -> None:
        self.analysis = analysis
        self.execution = execution
        self.git = None
        self.stale = False
        self.committed = defaultdict(list)
        self.working = defaultdict(list)
        self.untracked = set()
        self.baseline_passed = set()
        if execution["phase"] == "head":
            for saved in analysis["test_executions"]:
                if saved["phase"] == "base":
                    names = Counter((case["name"], case["classname"]) for case in saved["test_cases"])
                    self.baseline_passed.update(
                        (case["name"], case["classname"]) for case in saved["test_cases"]
                        if case["status"] == "passed" and names[case["name"], case["classname"]] == 1
                    )
        if analysis["origin"] != "benchmark":
            try:
                self.git = GitAnalyzer().inspect(
                    analysis["project"]["local_path"], base=analysis["base_ref"], head=analysis["head_ref"],
                )
            except (OSError, RuntimeError, ValueError):
                pass
            if self.git and self.git.is_repository is True:
                self.stale = bool(
                    (analysis["head_ref"] and analysis["head_ref"] != self.git.current_commit)
                    or (analysis["working_tree_status"] in {"clean", "dirty"}
                        and self.git.working_tree_status in {"clean", "dirty"}
                        and analysis["working_tree_status"] != self.git.working_tree_status)
                )
                for index, entries in ((self.committed, self.git.comparison.changed_files),
                                       (self.working, self.git.local_changes)):
                    for change in entries:
                        for path in {change.path, change.old_path} - {None}:
                            index[os.path.normcase(path)].append(change)
                self.untracked = {os.path.normcase(path) for path in self.git.untracked_files}
        self.source = ProjectSource(analysis, execution["phase"], readable=not self.stale)

    def _correlation(self, static: SourceContext) -> tuple[dict, list[Evidence]]:
        data = {"status": "repository_unavailable", "base_ref": None, "head_ref": None, "matches": [],
                "working_tree_status": None, "observed_after_run": True}
        git = self.git
        if git is None or git.is_repository is not True:
            if git is not None and git.status != "not_git":
                data["status"] = "insufficient_data"
            return data, []
        data.update(base_ref=git.comparison.base_ref, head_ref=git.comparison.head_ref,
                    working_tree_status=git.working_tree_status)
        data["status"] = "insufficient_data"
        if self.stale:
            return data, [Evidence("stale_git", "Les références ou l’état de travail ont changé depuis l’exécution enregistrée.")]
        locations = tuple(dict.fromkeys(item for item in (static.source, static.test) if item))
        if not locations:
            return data, []
        evidence = []
        matches = []
        prefix = git.project_subdirectory
        comparison = git.comparison
        for location in locations:
            repo_path = f"{prefix}/{location.file}" if prefix not in {None, "", "."} else location.file
            normalized = os.path.normcase(repo_path)
            for change in self.committed[normalized]:
                span = next((hunk for hunk in change.hunks
                             if location.line and hunk.new_start <= location.line < hunk.new_start + hunk.new_count), None)
                match = {"file": location.file, "kind": "commit", "status": change.status, "line_overlap": span is not None}
                if span is not None:
                    match["new_hunk"] = {"start": span.new_start, "count": span.new_count}
                matches.append(match)
                evidence.append(Evidence(
                    "git_hunk" if span else "git_file",
                    "Le hunk du côté cible couvre la ligne indiquée." if span else "Le fichier apparaît dans le diff des commits.",
                    location.file, location.line if span else None,
                ))
            for entry in self.working[normalized]:
                matches.append({"file": location.file, "kind": "working_tree", "line_overlap": None,
                                "status": f"{entry.index_status}{entry.worktree_status}"})
                evidence.append(Evidence("git_working_tree", "Une modification locale de ce fichier a été observée.",
                                         location.file))
            if normalized in self.untracked and self.source.exists(location.file):
                matches.append({"file": location.file, "kind": "untracked", "line_overlap": None, "status": "??"})
                evidence.append(Evidence("git_untracked", "Ce fichier lié au test est présent dans les fichiers non suivis.",
                                         location.file))
        data["matches"] = matches
        if matches:
            data["status"] = "possible_link"
        elif comparison.status == "available":
            data["status"] = "no_obvious_link"
        return data, evidence

    def analyze(self, failure: Failure) -> Inference:
        static = self.source.inspect(failure)
        proof = [*failure.evidence, *static.evidence]
        categories = list(failure.categories)
        correlation, git_evidence = self._correlation(static)
        proof.extend(git_evidence)
        baseline = (failure.test_name, failure.classname) in self.baseline_passed
        if baseline:
            proof.append(Evidence("baseline_passed", "Le même test a réussi lors de l’exécution de référence enregistrée."))
        if baseline or any(match["line_overlap"] is True for match in correlation["matches"]):
            categories.append("POTENTIAL_REGRESSION")
        if "FIXTURE_ERROR" in categories:
            proof.append(Evidence("fixture_phase", "La trace ou le résultat identifie une erreur de fixture."))
        if "MOCK_ERROR" in categories:
            proof.append(Evidence("mock_observation", "La trace ou le message identifie une vérification de mock."))
        if ((failure.error_type == "AssertionError" and static.source and "literal_assertion_failure" not in static.signals)
                or (failure.error_type == "CUSTOM_EXCEPTION" and static.source_from_trace)):
            categories.append("BUSINESS_LOGIC")
        types = _OPERAND_TYPES.search(failure.error_message or "")
        if failure.error_type == "TypeError" and types and set(types.groups()) <= _BUILTIN_TYPES:
            proof.append(Evidence("operand_types", f"Types signalés par l’exception : {types[1]} et {types[2]}."))
        if self.stale:
            proof.append(Evidence("source_not_replayed", "Le code actuel peut différer de celui qui a produit la trace."))
        hypotheses = _hypotheses(failure, static, stale=self.stale or self.source.root is None)
        affected = static.test if hypotheses[0].scope == "test" else static.source or static.test
        return Inference(affected, static, tuple(dict.fromkeys(categories)), tuple(proof),
                         tuple(hypotheses), correlation)
