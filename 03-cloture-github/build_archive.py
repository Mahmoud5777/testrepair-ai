"""Build a local release archive from repository files and selected evidence directories."""

import argparse
import hashlib
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "testrepair-ai"
EXCLUDED = {".git", ".venv", "venv", ".pytest_cache", "__pycache__", ".pytest-tmp",
            ".validation", "dist", "build", ".codex", ".aws", ".agents"}
CREDENTIALS = re.compile(
    rb"\b(?:gsk_[A-Za-z0-9_-]{16,}|(?:sk|xai)-[A-Za-z0-9_-]{20,}|"
    rb"gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})"
    rb"|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"
)


def _safe(path: Path) -> bool:
    return not (
        any(
            part.casefold() in EXCLUDED or part.casefold().startswith(".env")
            or part.casefold().endswith(".egg-info") for part in path.parts
        )
        or path.suffix.casefold() in {".pyc", ".pyo", ".zip", ".key", ".pem", ".tmp"}
        or path.name == ".campaign.lock"
    )


def _paths(evidence_dirs: list[Path]) -> list[Path]:
    output = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
    )
    relative = {Path(entry.decode("utf-8")) for entry in output.split(b"\0") if entry}
    for location in evidence_dirs:
        directory = (ROOT / location).resolve(strict=True)
        if not directory.is_dir() or not directory.is_relative_to(ROOT / "results"):
            raise ValueError("Le dossier de preuves doit être situé sous results/.")
        relative.update(path.relative_to(ROOT) for path in directory.rglob("*") if path.is_file())
    return sorted(path for path in relative if _safe(path))


def build(destination: Path, evidence_dirs: list[Path]) -> tuple[int, str]:
    paths = _paths(evidence_dirs)
    keys = [value.encode("utf-8") for name in ("GROQ_API_KEY", "OPENAI_API_KEY", "TESTREPAIR_API_KEY")
            if (value := os.getenv(name))]
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with ZipFile(temporary_path, mode="w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for relative in paths:
                path = ROOT / relative
                if not path.exists():
                    continue
                if not path.is_file() or path.is_symlink() or path.resolve() != path:
                    raise ValueError(f"Fichier lié ou irrégulier : {relative.as_posix()}")
                data = path.read_bytes()
                if CREDENTIALS.search(data) or any(key in data for key in keys):
                    raise ValueError(f"Identifiant sensible possible dans {relative.as_posix()}")
                item = ZipInfo(f"{PREFIX}/{relative.as_posix()}", (2026, 1, 1, 0, 0, 0))
                item.external_attr = 0o100644 << 16
                archive.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(temporary_path) as archive:
            if archive.testzip() is not None or f"{PREFIX}/pyproject.toml" not in archive.namelist():
                raise ValueError("Contrôle d’intégrité du ZIP échoué.")
            count = len(archive.namelist())
        sha256 = hashlib.sha256(temporary_path.read_bytes()).hexdigest()
        temporary_path.replace(destination)
        return count, sha256
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--results", type=Path, action="append", default=[])
    args = parser.parse_args()
    destination = (ROOT / args.output).resolve()
    count, sha256 = build(destination, args.results)
    print(f"{destination}\n{count} fichiers\nSHA-256 {sha256}")


if __name__ == "__main__":
    main()
