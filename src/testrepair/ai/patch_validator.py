"""Safety validation for AI-generated unified diffs.

Only modifications inside a scenario's tests/ directory are accepted.
This module validates a patch; it does not apply it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath


class InvalidPatch(ValueError):
    """Raised when a generated patch violates the repair safety policy."""


@dataclass(frozen=True)
class PatchValidation:
    valid: bool
    files: tuple[str, ...]
    scenario_id: str | None = None


_SKIP_PATTERNS = (
    re.compile(r"pytest\s*\.\s*mark\s*\.\s*(skip|skipif|xfail)\b", re.I),
    re.compile(r"@unittest\s*\.\s*skip", re.I),
    re.compile(r"\bpytestmark\s*=\s*pytest\s*\.\s*mark\s*\.\s*(skip|skipif|xfail)\b", re.I),
)
_NEUTRAL_ASSERTIONS = (
    re.compile(r"^\s*assert\s+(True|1\s*==\s*1|False\s*==\s*False)\s*(?:#.*)?$"),
    re.compile(r"^\s*assert\s+([A-Za-z_]\w*)\s*==\s*\1\s*(?:#.*)?$"),
)
_HUNK_HEADER = re.compile(r"@@ -[0-9]{1,9}(?:,([0-9]{1,9}))? \+[0-9]{1,9}(?:,([0-9]{1,9}))? @@.*")
_INDEX_HEADER = re.compile(r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100(?:644|755))?")
_NO_NEWLINE = "\\ No newline at end of file"
_ASSERTION_LINE = re.compile(
    r"^\s*(assert\b|self\.assert[A-Z]\w*\s*\(|pytest\.raises\s*\()"
)
_FORBIDDEN_ADDED = (
    re.compile(r"^\s*(pass|return(?:\s+None)?|raise\s+NotImplementedError)\s*(?:#.*)?$"),
    re.compile(r"\bpytest\s*\.\s*skip\s*\("),
)


def _clean_diff_path(raw: str, marker: str) -> str:
    """Extract and normalize a path from a ---/+++ unified-diff header."""
    value = raw[len(marker):].strip()
    if not value:
        raise InvalidPatch("En-tête de fichier sans chemin.")

    # Git may append a timestamp after a tab.
    value = value.split("\t", 1)[0].strip()

    if value == "/dev/null":
        raise InvalidPatch("La création ou suppression de fichiers est interdite.")
    if "\\" in value or "\x00" in value:
        raise InvalidPatch("Chemin contenant un séparateur ou caractère interdit.")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise InvalidPatch("Les chemins absolus sont interdits.")

    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise InvalidPatch("Chemin invalide ou traversal détecté.")

    if parts[0] in {"a", "b"}:
        parts = parts[1:]

    if not parts:
        raise InvalidPatch("Chemin de fichier invalide.")

    normalized = PurePosixPath(*parts).as_posix()
    return normalized


def _is_allowed_test_path(path: str, scenario_id: str | None) -> bool:
    parts = path.split("/")
    if scenario_id:
        return (
            len(parts) >= 4
            and parts[0] == "scenarios"
            and parts[1] == scenario_id
            and parts[2] == "tests"
        )
    # Without an explicit scenario, accept a conventional tests/ path or
    # any scenario-local tests/ path. The caller should pass scenario_id
    # whenever it is available.
    return (
        (len(parts) >= 2 and parts[0] == "tests")
        or (len(parts) >= 4 and parts[0] == "scenarios" and parts[2] == "tests")
    )


def validate_patch(
    patch: str,
    scenario_id: str | None = None,
) -> PatchValidation:
    """Validate unified diff paths and reject obvious test-neutralization.

    Without a workspace this validates the declared counts literally.
    Returns a PatchValidation on success; raises InvalidPatch on rejection.
    """
    if not isinstance(patch, str) or not patch.strip():
        raise InvalidPatch("Le patch doit être une chaîne non vide.")

    if "\x00" in patch:
        raise InvalidPatch("Le patch contient un caractère NUL.")

    normalized = patch.replace("\r\n", "\n")
    if "\r" in normalized:
        raise InvalidPatch("Fin de ligne invalide dans le diff.")
    lines = normalized.rstrip("\n").split("\n")
    file_pairs: list[tuple[str, str]] = []
    added_lines: list[str] = []
    removed_lines: list[str] = []
    file_has_hunk = False
    old_remaining = new_remaining = 0
    previous_body_line = False

    i = 0
    while i < len(lines):
        line = lines[i]

        if line == _NO_NEWLINE:
            if not previous_body_line:
                raise InvalidPatch("Indication de fin de fichier mal placée.")
            previous_body_line = False
            i += 1
            continue
        previous_body_line = False
        if old_remaining or new_remaining:
            marker = line[:1]
            if marker not in {" ", "-", "+"}:
                raise InvalidPatch("Compteurs du hunk incohérents.")
            old_remaining -= marker != "+"
            new_remaining -= marker != "-"
            if old_remaining < 0 or new_remaining < 0:
                raise InvalidPatch("Compteurs du hunk incohérents.")
            if marker == "+":
                added_lines.append(line[1:])
            elif marker == "-":
                removed_lines.append(line[1:])
            previous_body_line = True
            i += 1
            continue

        if line.startswith("diff --git "):
            i += 1
            if i < len(lines) and _INDEX_HEADER.fullmatch(lines[i]):
                i += 1
            if i >= len(lines) or not lines[i].startswith("--- "):
                raise InvalidPatch("En-tête Git sans diff de fichier.")
            continue

        if line.startswith("--- "):
            if file_pairs and not file_has_hunk:
                raise InvalidPatch("Chaque fichier doit contenir une modification.")
            if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
                raise InvalidPatch("Chaque fichier doit avoir les en-têtes --- et +++.")
            old_path = _clean_diff_path(line, "--- ")
            new_path = _clean_diff_path(lines[i + 1], "+++ ")
            if old_path != new_path:
                raise InvalidPatch("Les renommages et déplacements de fichiers sont interdits.")
            if not _is_allowed_test_path(old_path, scenario_id):
                raise InvalidPatch(
                    f"Modification hors du dossier tests autorisé : {old_path}"
                )
            file_pairs.append((old_path, new_path))
            file_has_hunk = False
            i += 2
            continue

        if header := _HUNK_HEADER.fullmatch(line):
            if not file_pairs:
                raise InvalidPatch("Hunk détecté avant les en-têtes de fichier.")
            old_remaining, new_remaining = int(header[1] or "1"), int(header[2] or "1")
            if not (old_remaining or new_remaining):
                raise InvalidPatch("Hunk vide.")
            file_has_hunk = True
            i += 1
            continue

        if line:
            raise InvalidPatch("Contenu inattendu en dehors d'un hunk.")
        i += 1

    if old_remaining or new_remaining:
        raise InvalidPatch("Compteurs du hunk incohérents.")
    if not file_pairs:
        raise InvalidPatch("Aucun fichier modifié détecté dans le diff.")

    if not file_has_hunk:
        raise InvalidPatch("Le patch ne contient aucun bloc de modification (@@).")

    for line in added_lines:
        if any(pattern.search(line) for pattern in _SKIP_PATTERNS):
            raise InvalidPatch("L'ajout de marqueurs skip/xfail est interdit.")
        if any(pattern.search(line) for pattern in _FORBIDDEN_ADDED):
            raise InvalidPatch("Le patch contient une neutralisation évidente de test.")
        if any(pattern.match(line) for pattern in _NEUTRAL_ASSERTIONS):
            raise InvalidPatch("Une assertion triviale ou neutralisée est interdite.")

    removed_assertions = [line for line in removed_lines if _ASSERTION_LINE.match(line)]
    if removed_assertions:
        raise InvalidPatch(
            "La suppression d'assertions ou de vérifications pytest.raises est interdite."
        )

    return PatchValidation(
        valid=True,
        files=tuple(dict.fromkeys(old for old, _ in file_pairs)),
        scenario_id=scenario_id,
    )
