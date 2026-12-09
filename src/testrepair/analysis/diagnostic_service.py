"""Build an evidence-based, persistent report for a recorded pytest execution."""

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from testrepair.ai.provider import AIProvider
from testrepair.persistence import AnalysisStore

from .diagnostic_ai import PROMPT_VERSION, Advice, ask_advisor
from .diagnostic_contract import DiagnosticContractV1, DiagnosticVerification, ExaminedState, TechnicalStatus
from .diagnostic_inputs import SavedInputs, load_inputs
from .failures import Failure, FailureAnalyzer
from .python_comparison import COMPARISON_LIMITATIONS, compare_executions
from .python_diagnosis import BusinessAssessment, EqualityDiagnosisEngine
from .root_cause import Hypothesis, Inference, RootCauseAnalyzer

_CONFIDENCE = {
    "high": "Le statut enregistré établit directement cette cause immédiate.",
    "medium": "Les observations soutiennent cette explication. Le contrat métier et les causes en amont restent à vérifier.",
    "low": "Les preuves disponibles laissent plusieurs origines possibles ou un contexte incomplet.",
}
_TECHNICAL_STATUSES = {"environment_error", "timeout", "cancelled"}


@dataclass(frozen=True)
class _DiagnosticCase:
    failure: Failure
    inference: Inference
    evidence: list[dict]
    assessment: BusinessAssessment | None
    status: TechnicalStatus

    @property
    def can_ask_advisor(self) -> bool:
        return self.assessment is None or self.status not in _TECHNICAL_STATUSES


def _execution(analysis: dict, execution_id: int | None) -> dict:
    executions = analysis["test_executions"]
    if execution_id is not None:
        selected = next((item for item in executions if item["id"] == execution_id), None)
    else:
        selected = next((item for item in reversed(executions) if item["phase"] == "head"),
                        executions[-1] if executions else None)
    if selected is None:
        raise ValueError("No matching saved test execution. Record or select an execution first.")
    if selected["framework"] not in {"pytest", "junit"}:
        raise ValueError("Diagnosis supports pytest and JUnit executions.")
    return selected


def _evidence(inference: Inference, *, captured: bool) -> list[dict]:
    facts = [item for item in inference.evidence if not captured or item.file is None]
    return [{"id": f"e{index}", **asdict(item)} for index, item in enumerate(facts, 1)]


def _support(hypothesis: Hypothesis, evidence: list[dict]) -> list[str]:
    return [item["id"] for item in evidence if item["kind"] in hypothesis.evidence_kinds]


def _anonymous_case(
    case_id: str, failure: Failure, inference: Inference, evidence: list[dict],
    assessment: BusinessAssessment | None,
) -> dict:
    # Only internally generated labels and temporary identifiers cross this boundary.
    test = inference.static.test
    source = inference.static.source
    case = {
        "case": case_id, "error_type": failure.error_type, "phase": failure.phase,
        "categories": list(inference.categories), "git_relation": inference.git_correlation["status"],
        "evidence": [
            {"id": item["id"], "type": item["kind"], "role": (
                item.get("role") or ("test" if test and item["file"] == test.file else
                "source" if source and item["file"] == source.file else "execution"
                )
            )}
            for item in evidence if item["id"].startswith("e")
        ],
        "hypotheses": [
            {"id": choice.code, "scope": choice.scope, "confidence_ceiling": choice.confidence,
             "evidence": _support(choice, evidence)}
            for choice in inference.hypotheses
        ],
    }
    if assessment and assessment.category != "uncertain":
        case["business_candidate"] = {
            "category": assessment.category,
            "confidence_ceiling": assessment.confidence,
            "required_evidence": list(assessment.required_evidence_ids),
        }
    transition = next((item for item in evidence if item["kind"] == "base_head_test_results"), None)
    if transition:
        case["comparison"] = {"base_status": transition["base"]["status"], "head_status": transition["head"]["status"]}
    return case


def _decision(choice: Hypothesis, evidence: list[str], *, confidence: str | None = None) -> dict:
    level = confidence or choice.confidence
    return {
        "hypothesis": choice.code, "root_cause": choice.cause, "scope": choice.scope,
        "confidence": level, "confidence_reason": _CONFIDENCE[level], "evidence_ids": evidence,
    }


def _diagnosis(
    analysis_id: str, execution_id: int, position: int, failure: Failure, inference: Inference,
    evidence: list[dict], advice: Advice | None, created_at: str,
) -> dict:
    primary = inference.hypotheses[0]
    deterministic = _decision(primary, _support(primary, evidence))
    choices = {hypothesis.code: hypothesis for hypothesis in inference.hypotheses}
    selected = deterministic
    backend = "deterministic"
    ai = None
    alternatives = [choice.code for choice in inference.hypotheses[1:]]
    location = inference.affected
    if advice is not None:
        proposal = advice.decisions.get(f"d{position}")
        if proposal is None:
            ai = {"status": "fallback", "reason": advice.status}
            backend = "deterministic_fallback"
        elif proposal.get("category") == "uncertain":
            ai = {"status": "abstained", "category": "uncertain", "evidence_ids": proposal["evidence"]}
            backend = "ai"
        elif "category" in proposal:
            ai = {"status": "accepted", "category": proposal["category"], "evidence_ids": proposal["evidence"],
                  "confidence": proposal["confidence"]}
            backend = "ai"
        else:
            chosen = choices[proposal["hypothesis"]]
            selected = _decision(chosen, proposal["evidence"], confidence=proposal["confidence"])
            ai = {"status": "accepted", "proposal": selected}
            backend = "ai"
            alternatives = list(dict.fromkeys(
                [*proposal["alternatives"], *(code for code in choices if code != chosen.code)]
            ))
            if chosen.scope == "test":
                location = inference.static.test or location
            elif chosen.scope == "application":
                location = inference.static.source or location
    return {
        "diagnostic_id": uuid5(NAMESPACE_URL, f"testrepair:{analysis_id}:{execution_id}:failure:{position}").hex,
        "analysis_id": analysis_id, "execution_id": execution_id, "test_name": failure.test_name,
        "error_type": failure.error_type, "error_message": failure.error_message, "phase": failure.phase,
        "categories": list(inference.categories), "root_cause": selected["root_cause"], "scope": selected["scope"],
        "affected_file": location.file if location else None, "affected_line": location.line if location else None,
        "test_location": asdict(inference.static.test) if inference.static.test else None,
        "source_location": asdict(inference.static.source) if inference.static.source else None,
        "evidence": evidence, "supporting_evidence_ids": selected["evidence_ids"],
        "alternative_hypotheses": [
            _decision(choices[code], _support(choices[code], evidence)) for code in alternatives
            if choices[code].cause is not None
        ],
        "confidence": selected["confidence"], "confidence_reason": selected["confidence_reason"],
        "git_correlation": inference.git_correlation, "analysis_backend": backend, "created_at": created_at,
        "deterministic": deterministic, "ai": ai,
    }


def _structured_diagnosis(
    diagnostic: dict, state: ExaminedState, technical_status: TechnicalStatus, advice: Advice | None, now: datetime,
    assessment: BusinessAssessment,
) -> dict:
    interrupted = technical_status in _TECHNICAL_STATUSES
    ai = diagnostic["ai"]
    provider = None
    if advice is not None and ai is not None and ai["status"] in {"abstained", "accepted"}:
        provider = {
            "provider": advice.provider, "model": advice.model, "requested_model": advice.model,
            "served_model": advice.served_model,
        }
    evidence = diagnostic["evidence"]
    references = list(dict.fromkeys([
        *assessment.evidence_ids, *diagnostic["supporting_evidence_ids"], *(ai or {}).get("evidence_ids", []),
    ]))
    candidates = [diagnostic["deterministic"], *diagnostic["alternative_hypotheses"]]
    if ai and "proposal" in ai:
        candidates.insert(0, ai["proposal"])
    hypotheses = {}
    for item in candidates:
        hypotheses.setdefault(item["hypothesis"], item)
    verification = DiagnosticVerification(
        state, technical_status, frozenset(item["id"] for item in evidence),
        frozenset(item["requirement_id"] for item in evidence if item["kind"] == "requirement"),
    )
    category = assessment.category
    reason = assessment.reason
    confidence = assessment.confidence
    missing = list(assessment.missing)
    if ai and ai["status"] == "abstained" and category != "uncertain":
        category, confidence = "uncertain", "low"
        reason = "Le fournisseur a exprimé une abstention valide sur la conclusion proposée par le moteur local."
        missing.append("Confirmation indépendante du lien entre l’exigence et le résultat observé.")
    elif ai and "category" in ai and "confidence" in ai:
        confidence = ai["confidence"]
    summary = {
        "bug_probable": "Le comportement observé contredit une exigence applicable.",
        "test_obsolete": "L’assertion conserve une attente remplacée par une exigence documentée.",
        "uncertain": reason,
    }[category]
    justification = reason
    if category == "bug_probable" and confidence == "low":
        justification = "L’exigence et le résultat sont reliés. La conclusion est limitée aux observations vérifiées."
    if interrupted:
        summary = "L’exécution n’a pas permis une évaluation fonctionnelle."
        confidence, justification = diagnostic["confidence"], diagnostic["confidence_reason"]
    contract = DiagnosticContractV1.model_validate({
        "contract_version": "1.0",
        "business_category": None if interrupted else category,
        "technical_status": technical_status,
        "summary": summary,
        "explanation": diagnostic["root_cause"] if interrupted else reason,
        "evidence_ids": references,
        "hypotheses": [
            {"id": item["hypothesis"], "summary": item["root_cause"], "confidence": item["confidence"],
             "evidence_ids": item["evidence_ids"]}
            for item in hypotheses.values()
        ],
        "confidence": confidence,
        "confidence_justification": justification,
        "missing_information": [] if interrupted else missing,
        "limitations": [] if interrupted else list(assessment.limitations),
        "requirement_ids": [] if interrupted else list(assessment.requirement_ids),
        "expected_behavior": None if interrupted else assessment.expected,
        "observed_behavior": None if interrupted else assessment.observed,
        "examined_state": state,
        "provider": provider,
        "prompt_version": PROMPT_VERSION if advice and advice.provider else None,
        "created_at": now,
    }, context=verification)
    return contract.model_dump(mode="json")


def _use_captured_locations(diagnostic: dict) -> None:
    excerpts = [item for item in diagnostic["evidence"] if item["kind"] == "code_excerpt"]
    for role in ("test", "source"):
        excerpt = next((item for item in excerpts if item["role"] == role), None)
        diagnostic[f"{role}_location"] = {"file": excerpt["file"], "line": excerpt["line"]} if excerpt else None
    location = diagnostic["test_location"] if diagnostic["scope"] == "test" else diagnostic["source_location"]
    location = location or diagnostic["test_location"]
    diagnostic["affected_file"] = location["file"] if location else None
    diagnostic["affected_line"] = location["line"] if location else None


def _requirement_context(inputs: SavedInputs | None) -> dict:
    if inputs is None or inputs.data.requirements is None:
        return {
            "status": "unavailable", "items": [],
            "warnings": ["Les exigences métier de cet état n’ont pas pu être relues depuis l’exécution enregistrée."],
            "artifact_id": None,
        }
    requirements = inputs.data.requirements
    return {
        "status": requirements.status, "items": [asdict(item) for item in requirements.items],
        "warnings": list(requirements.warnings), "artifact_id": inputs.artifact_id,
    }


class DiagnosticService:
    def __init__(
        self, store: AnalysisStore, *, provider: AIProvider | None = None, active_provider: str | None = None,
    ) -> None:
        self.store = store
        self.provider = provider
        self.active_provider = active_provider

    def diagnose(
        self, analysis_id: str, *, execution_id: int | None = None,
        backend: str = "deterministic", ai_timeout: float = 60, model: str | None = None,
        base_analysis_id: str | None = None,
        ai_retries: int = 0, failover: str = "sequential",
    ) -> dict:
        if backend not in {"deterministic", "ai"}:
            raise ValueError("Unknown diagnostic backend.")
        if not 0 <= ai_retries <= 2 or failover not in {"first", "sequential"}:
            raise ValueError("Invalid provider retry or failover policy.")
        analysis = self.store.get_analysis(analysis_id)
        execution = _execution(analysis, execution_id)
        external = analysis["origin"] == "external"
        external_java = external and execution["framework"] == "junit"
        if base_analysis_id is not None and not external:
            raise ValueError("A baseline analysis can only be linked to an external test execution.")
        engine = None
        captured = False
        if external:
            inputs = load_inputs(self.store, analysis, execution)
            requirements = _requirement_context(inputs)
            comparison = compare_executions(self.store, analysis, execution, inputs, base_analysis_id=base_analysis_id)
            engine = EqualityDiagnosisEngine(inputs, execution, requirements, comparison)
            captured = external_java or (inputs is not None and inputs.data.pytest_observations is not None)
        failures, warnings, runtime = FailureAnalyzer(self.store).analyze(analysis, execution)
        results = []
        if failures:
            root = RootCauseAnalyzer(analysis, execution)
            for failure in failures:
                inference = root.analyze(failure)
                evidence = _evidence(inference, captured=captured)
                assessment = engine.assess(failure, evidence) if engine is not None else None
                status = execution["status"]
                if (
                    external and not external_java and status == "failed" and failure.phase == "fixture"
                    and failure.error_type in {"ModuleNotFoundError", "ImportError", "FixtureLookupError"}
                ):
                    status = "environment_error"
                results.append(_DiagnosticCase(failure, inference, evidence, assessment, status))
        advice = None
        if backend == "ai":
            anonymous = [
                _anonymous_case(f"d{index}", case.failure, case.inference, case.evidence, case.assessment)
                for index, case in enumerate(results, 1) if case.can_ask_advisor
            ]
            advice = (
                Advice({}, "not_applicable") if external_java or (results and not anonymous)
                else ask_advisor(self.store, analysis_id, anonymous, provider=self.provider, model=model,
                                 timeout=ai_timeout, retries=ai_retries, failover=failover,
                                 active_provider=self.active_provider)
            )
        now = datetime.now(UTC)
        diagnoses = [
            _diagnosis(analysis_id, execution["id"], position, case.failure, case.inference, case.evidence,
                       advice if case.can_ask_advisor else None, now.isoformat())
            for position, case in enumerate(results, 1)
        ]
        if external:
            observed = inputs.data if inputs is not None else None
            for diagnostic, case in zip(diagnoses, results, strict=True):
                state = ExaminedState(
                    analysis_id=analysis["id"], execution_id=execution["id"], phase=execution["phase"],
                    commit=observed.commit if observed else None,
                    working_tree_status=observed.working_tree_status if observed else None,
                    workspace_mode=observed.workspace_mode if observed else None, test_result_id=case.failure.result_id,
                )
                diagnostic["contract"] = _structured_diagnosis(
                    diagnostic, state, case.status, advice if case.can_ask_advisor else None, now, case.assessment,
                )
                if captured:
                    _use_captured_locations(diagnostic)
        counts = dict(Counter(item["error_type"] for item in diagnoses))
        effective = {item["analysis_backend"] for item in diagnoses}
        project = analysis["project"]
        report = {
            "schema_version": 1, "analysis_id": analysis_id, "origin": analysis["origin"],
            "project": {key: project.get(key) for key in ("name", "local_path", "language", "framework", "build_tool")},
            "execution": {key: execution[key] for key in ("id", "phase", "attempt", "framework", "status", "exit_code")},
            "environment": {key: runtime.get(key) for key in (
                ("java_version", "build_tool") if execution["framework"] == "junit"
                else ("python_version", "pytest_version", "source")
            )},
            "failed_test_count": sum(item["test_name"] is not None and item["phase"] != "collection" for item in diagnoses),
            "error_categories": counts, "diagnostic_count": len(diagnoses), "created_at": now.isoformat(),
            "requested_backend": backend,
            "analysis_backend": next(iter(effective)) if len(effective) == 1 else "mixed" if effective else "deterministic",
            "advisor": None if advice is None else {
                "status": advice.status, "provider": advice.provider, "model": advice.model,
                "accepted_count": len(advice.decisions), "fallback_reason": advice.fallback_reason,
                "skipped_providers": advice.skipped_providers,
                "abstained_count": sum(item.get("category") == "uncertain" for item in advice.decisions.values()),
            },
            "warnings": warnings, "diagnostics": diagnoses,
        }
        workspace = analysis["options"].get("execution", {}).get("workspace")
        if isinstance(workspace, dict):
            report["workspace"] = workspace
        if external:
            business_counts = Counter(item["contract"]["business_category"] for item in diagnoses)
            business_counts.pop(None, None)
            diagnostic_status = {
                "passed": "no_failures", "failed": "diagnosed",
            }.get(execution["status"], execution["status"])
            if results and all(case.status == "environment_error" for case in results):
                diagnostic_status = "environment_error"
            report["diagnostic_status"] = diagnostic_status
            framework = "JUnit" if external_java else "pytest"
            report["summary"] = {
                "no_failures": "Aucun échec nécessitant un diagnostic dans les résultats enregistrés.",
                "diagnosed": f"{len(diagnoses)} diagnostic(s) sur les échecs {framework} enregistrés.",
                "environment_error": f"Une erreur d’environnement a empêché une exécution fiable de {framework}.",
                "timeout": f"L’exécution {framework} a dépassé le délai.",
                "cancelled": f"L’exécution {framework} a été interrompue.",
            }[diagnostic_status]
            report["business_categories"] = dict(business_counts)
            report["test_totals"] = dict(Counter(item["status"] for item in execution["test_cases"]))
            report["execution"].update({key: execution[key] for key in ("command", "error", "duration_seconds")})
            project_options = analysis["options"].get("project", {})
            report["environment"].update({
                "dependency_manager": project_options.get("dependency_manager"),
                "dependency_files": project_options.get("dependency_files", []),
                "error_kind": analysis["options"].get("execution", {}).get("error_kind"),
            })
            if external_java:
                build = execution.get("details", {})
                report["execution"]["build"] = build
                report["environment"]["error_kind"] = build.get("error_kind")
            report["requirements"] = requirements
            report["comparison"] = comparison
            if advice is not None:
                report["advisor"].update({
                    "requested_model": advice.model, "served_model": advice.served_model,
                    "attempt_count": len(advice.attempts), "attempts": list(advice.attempts),
                })
            if comparison["status"] == "unavailable":
                report["warnings"].append(COMPARISON_LIMITATIONS[comparison["reason"]])
        return self.store.record_failure_report(analysis_id, execution["id"], report)

    def report(self, analysis_id: str, *, execution_id: int | None = None) -> dict:
        analysis = self.store.get_analysis(analysis_id)
        execution = _execution(analysis, execution_id)
        for report in analysis["failure_reports"]:
            if report["execution"]["id"] == execution["id"]:
                return report
        raise ValueError("No saved root-cause report for this execution. Run diagnose first.")
