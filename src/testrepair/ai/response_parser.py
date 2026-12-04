"""Strict parsing and semantic validation for RepairProposal v1.0."""
from __future__ import annotations
import json

DIAGNOSES = {"test_obsolete", "bug_probable", "incertain"}

class InvalidResponse(ValueError):
    pass

def parse_proposal(raw_text: str, expected_scenario_id: str | None = None) -> dict:
    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InvalidResponse(f"JSON invalide : {exc}") from None
    if not isinstance(data, dict):
        raise InvalidResponse("La réponse doit être un objet JSON.")
    required = {"schema_version", "scenario_id", "diagnosis", "justification", "missing_information", "patch"}
    missing = required - data.keys()
    extra = data.keys() - required
    if missing:
        raise InvalidResponse(f"Champs obligatoires absents : {sorted(missing)}")
    if extra:
        raise InvalidResponse(f"Champs non autorisés : {sorted(extra)}")
    if data["schema_version"] != "1.0":
        raise InvalidResponse("schema_version doit être '1.0'.")
    if not isinstance(data["scenario_id"], str) or not data["scenario_id"]:
        raise InvalidResponse("scenario_id doit être une chaîne non vide.")
    if expected_scenario_id and data["scenario_id"] != expected_scenario_id:
        raise InvalidResponse("scenario_id de la réponse différent du contexte.")
    if data["diagnosis"] not in DIAGNOSES:
        raise InvalidResponse(f"Diagnostic inconnu : {data['diagnosis']!r}")
    if not isinstance(data["justification"], str) or not data["justification"].strip():
        raise InvalidResponse("justification doit être une chaîne non vide.")
    if not isinstance(data["missing_information"], list) or not all(isinstance(x, str) for x in data["missing_information"]):
        raise InvalidResponse("missing_information doit être une liste de chaînes.")
    patch = data["patch"]
    if patch is not None and not isinstance(patch, str):
        raise InvalidResponse("patch doit être une chaîne ou null.")
    if data["diagnosis"] in {"bug_probable", "incertain"} and patch is not None:
        raise InvalidResponse("Un diagnostic bug_probable/incertain doit avoir patch=null.")
    if data["diagnosis"] == "test_obsolete" and not patch:
        raise InvalidResponse("Un diagnostic test_obsolete doit proposer un patch non vide.")
    if data["diagnosis"] == "incertain" and not data["missing_information"]:
        raise InvalidResponse("Un diagnostic incertain doit préciser les informations manquantes.")
    return data
