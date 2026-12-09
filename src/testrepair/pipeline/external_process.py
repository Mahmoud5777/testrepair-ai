"""Execute a child with bounded output and a deadline."""

import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from time import perf_counter

from .control import cancellation, checkpoint

_OUTPUT_LIMIT = 4 * 1024 * 1024
_SYSTEM_ENV = {
    "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "LANG", "LC_ALL", "LC_CTYPE",
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "XDG_RUNTIME_DIR",
}


@dataclass(frozen=True)
class ChildResult:
    command: tuple[str, ...]
    returncode: int | None
    stdout: str
    stderr: str
    duration_seconds: float
    stop_reason: str | None = None
    error: str | None = None


def child_environment(
    executable: Path, scratch: Path, *, workspace: Path | None = None, private_profile: bool = False,
) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() in _SYSTEM_ENV and key.upper() != "PATH"}
    system_paths = [part for part in os.get_exec_path() if Path(part.strip('"')).is_absolute()]
    env["PATH"] = os.pathsep.join([str(executable.parent), *system_paths])
    environment_root = executable.parent.parent
    if (environment_root / "pyvenv.cfg").is_file():
        env["VIRTUAL_ENV"] = str(environment_root)
    env.update(
        TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch),
        PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
        COVERAGE_FILE=str(scratch / ".coverage"),
    )
    if workspace is not None:
        env["GIT_CEILING_DIRECTORIES"] = str(workspace.parent)
    if private_profile:
        profile = scratch / "profile"
        profile.mkdir(exist_ok=True)
        for key in tuple(env):
            if key.upper() in {"HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "XDG_RUNTIME_DIR"}:
                env.pop(key)
        env.update({key: str(profile) for key in (
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME",
        )})
    return env


class _Capture:
    def __init__(self) -> None:
        self.data = bytearray()
        self.truncated = False

    def read(self, stream) -> None:
        try:
            with stream:
                while block := stream.read1(64 * 1024):
                    remaining = _OUTPUT_LIMIT - len(self.data)
                    self.data.extend(block[:remaining])
                    self.truncated |= len(block) > remaining
        except OSError:
            self.truncated = True

    def text(self) -> str:
        return self.data.decode("utf-8", errors="replace") + (
            "\n[TestRepair AI: output truncated]\n" if self.truncated else ""
        )


def _stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        if process.poll() is None:
            system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
            taskkill = system / "taskkill.exe"
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    cwd=system, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=3,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def run_child(command: tuple[str, ...], *, cwd: Path, env: dict[str, str], timeout: float) -> ChildResult:
    started = perf_counter()
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        checkpoint()
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, **options,
        )
    except KeyboardInterrupt:
        return ChildResult(command, None, "", "", perf_counter() - started, "cancelled")
    except (OSError, ValueError) as exc:
        return ChildResult(command, None, "", "", perf_counter() - started, "launch_error", str(exc))

    stdout, stderr = _Capture(), _Capture()
    readers = [
        Thread(target=capture.read, args=(stream,), daemon=True)
        for capture, stream in ((stdout, process.stdout), (stderr, process.stderr))
    ]
    for reader in readers:
        reader.start()
    reason = None
    try:
        if cancellation() is None:
            process.wait(timeout=max(0, timeout - (perf_counter() - started)))
        else:
            deadline = started + timeout
            while process.poll() is None:
                checkpoint()
                remaining = deadline - perf_counter()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    process.wait(timeout=min(remaining, 0.15))
                except subprocess.TimeoutExpired:
                    continue
    except subprocess.TimeoutExpired:
        reason = "timeout"
    except KeyboardInterrupt:
        reason = "cancelled"
    finally:
        if reason is not None:
            _stop(process)
            process.wait()
        for reader in readers:
            reader.join(timeout=1)
        if any(reader.is_alive() for reader in readers):
            _stop(process)
            for reader in readers:
                reader.join(timeout=1)
    return ChildResult(command, process.returncode, stdout.text(), stderr.text(), perf_counter() - started, reason)
