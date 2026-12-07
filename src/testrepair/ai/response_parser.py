"""Extract a single JSON object and validate RepairProposal v1.0."""
from __future__ import annotations

import json
import re

from contracts.models import SCHEMA_VERSION

DIAGNOSES = {"test_obsolete", "bug_probable", "incertain"}
_FENCE = re.compile(r"\x60\x60\x60(?:json)?[ \t]*\r?\n(.*?)\r?\n\x60\x60\x60", re.I | re.S)


def proposal_json_schema() -> dict:
    """Return the structural contract supported by strict Chat Completions."""
    properties = {
        "schema_version": {"type": "string", "enum": [SCHEMA_VERSION]},
        "scenario_id": {"type": "string"},
        "diagnosis": {"type": "string", "enum": sorted(DIAGNOSES)},
        "justification": {"type": "string"},
        "missing_information": {"type": "array", "items": {"type": "string"}},
        "patch": {"type": ["string", "null"]},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


PROPOSAL_FIELDS = tuple(proposal_json_schema()["required"])
_REQUIRED = frozenset(PROPOSAL_FIELDS)


class InvalidResponse(ValueError):
    pass


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidResponse("La réponse contient des champs JSON dupliqués.")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise InvalidResponse(f"Constante interdite en JSON : {value}.")


def parse_proposal(raw_text: str, expected_scenario_id: str | None = None) -> dict:
    if not isinstance(raw_text, str):
        raise InvalidResponse("La réponse doit être textuelle.")
    text = raw_text.strip().removeprefix("\ufeff").strip()
    if text.startswith("<think>"):
        _, close, text = text.partition("</think>")
        if not close:
            raise InvalidResponse("Bloc de raisonnement incomplet.")
        text = text.strip()
    if block := _FENCE.fullmatch(text):
        text = block[1]
    try:
        data = json.loads(text, object_pairs_hook=_unique_fields, parse_constant=_invalid_constant)
    except json.JSONDecodeError as exc:
        raise InvalidResponse(f"JSON invalide ou tronqué (ligne {exc.lineno}, colonne {exc.colno}).") from None
    except RecursionError:
        raise InvalidResponse("Profondeur JSON excessive.") from None
    except InvalidResponse:
        raise
    except ValueError:
        raise InvalidResponse("Valeur JSON invalide.") from None
    return validate_proposal(data, expected_scenario_id)


def validate_proposal(data: object, expected_scenario_id: str | None = None) -> dict:
    if not isinstance(data, dict):
        raise InvalidResponse("La réponse doit être un objet JSON.")
    if missing := _REQUIRED - data.keys():
        raise InvalidResponse(f"Champs obligatoires absents : {sorted(missing)}.")
    if data.keys() - _REQUIRED:
        raise InvalidResponse("Champs supplémentaires non autorisés.")
    if data["schema_version"] != SCHEMA_VERSION:
        raise InvalidResponse(f"schema_version doit valoir {SCHEMA_VERSION}.")
    scenario = data["scenario_id"]
    if not isinstance(scenario, str) or not re.fullmatch(r"S[0-9]{2}", scenario):
        raise InvalidResponse("scenario_id doit suivre le format S00.")
    if expected_scenario_id is not None and scenario != expected_scenario_id:
        raise InvalidResponse("scenario_id de la réponse différent du contexte.")
    diagnosis = data["diagnosis"]
    if not isinstance(diagnosis, str) or diagnosis not in DIAGNOSES:
        raise InvalidResponse("Diagnostic inconnu.")
    justification = data["justification"]
    if not isinstance(justification, str) or not justification.strip():
        raise InvalidResponse("justification doit être une chaîne non vide.")
    information = data["missing_information"]
    if not isinstance(information, list) or any(
        not isinstance(item, str) or not item.strip() for item in information
    ):
        raise InvalidResponse("missing_information doit contenir des chaînes non vides.")
    patch = data["patch"]
    if diagnosis == "test_obsolete":
        if not isinstance(patch, str) or not patch.strip():
            raise InvalidResponse("Un diagnostic test_obsolete doit proposer un patch non vide.")
    elif patch is not None:
        raise InvalidResponse("Un diagnostic bug_probable/incertain doit avoir patch=null.")
    if diagnosis == "incertain" and not information:
        raise InvalidResponse("Un diagnostic incertain doit préciser les informations manquantes.")
    try:
        for value in (justification, patch or "", *information):
            value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidResponse("La proposition contient du texte Unicode invalide.") from None
    return data
