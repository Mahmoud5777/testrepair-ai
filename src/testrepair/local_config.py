"""Read and atomically update per-user application configuration."""

import json
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


def config_directory() -> Path:
    default = Path.home() / ".testrepair-ai"
    return Path(os.environ.get("TESTREPAIR_CONFIG_DIR") or default).expanduser().absolute()


def checked_file(path: Path) -> None:
    if path.resolve() != path or path.is_symlink():
        raise ValueError("The local configuration path must be unlinked.")
    if path.exists():
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("The local configuration must be a private regular file.")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("The local configuration file must have mode 600.")


def write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    checked_file(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", prefix=".config-",
                                dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        checked_file(path)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class RuntimeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    test_timeout: float = Field(default=120, gt=0, le=7200)
    provider_timeout: float = Field(default=30, gt=0, le=120)
    provider_retries: int = Field(default=0, ge=0, le=2)
    failover: Literal["sequential", "first"] = "sequential"
    keep_workspace: bool = False
    storage_path: str | None = Field(default=None, max_length=2048)


def load_runtime_settings() -> RuntimeSettings:
    path = config_directory() / "settings.json"
    checked_file(path)
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            payload = json.loads(stream.read(16385))
        saved = RuntimeSettings.model_validate(payload)
    else:
        saved = RuntimeSettings()
    names = {
        "test_timeout": "TESTREPAIR_TEST_TIMEOUT",
        "provider_timeout": "TESTREPAIR_PROVIDER_TIMEOUT",
        "provider_retries": "TESTREPAIR_PROVIDER_RETRIES",
        "failover": "TESTREPAIR_PROVIDER_FAILOVER",
        "keep_workspace": "TESTREPAIR_KEEP_WORKSPACE",
    }
    overrides = {key: os.environ[name] for key, name in names.items() if name in os.environ}
    return RuntimeSettings.model_validate(saved.model_dump() | overrides)


def save_runtime_settings(settings: RuntimeSettings) -> None:
    write_private_file(config_directory() / "settings.json", settings.model_dump_json(indent=2) + "\n")
