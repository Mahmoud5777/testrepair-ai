"""Produce a Git diff of the public source snapshots."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .scenarios import Scenario
from .workspace import write_files


def git_environment(workspace: Path, *, isolated: bool = True) -> dict[str, str]:
    names = {"PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "TMPDIR"}
    if not isolated:
        names |= {
            "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "XDG_CONFIG_HOME",
            "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
            "GIT_CEILING_DIRECTORIES",
        }
    env = {key: value for key, value in os.environ.items() if key.upper() in names}
    env["LC_ALL"] = "C"
    if isolated:
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        env["GIT_CEILING_DIRECTORIES"] = str(workspace.resolve().parent)
    return env


def source_diff(scenario: Scenario) -> str:
    with TemporaryDirectory(prefix="testrepair-diff-") as temp:
        root = Path(temp)
        write_files(root / "before", scenario.before_files)
        write_files(root / "after", scenario.after_files)
        result = subprocess.run(
            ["git", "diff", "--no-index", "--no-color", "--no-ext-diff", "--no-textconv",
             "--", "before", "after"],
            cwd=root, capture_output=True, encoding="utf-8", errors="replace",
            env=git_environment(root), timeout=10,
        )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"git diff failed: {result.stderr.strip()}")
    return result.stdout
