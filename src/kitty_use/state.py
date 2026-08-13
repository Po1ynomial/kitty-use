import json
import os
import shutil
from pathlib import Path
from typing import Any, BinaryIO

from kitty_use.constants import APP_NAME, LEGACY_STATE_SCHEMA_VERSION, STATE_SCHEMA_VERSION
from kitty_use.errors import CliError
from kitty_use.values import is_number, is_plain_int


def runtime_dir() -> Path:
    xdg_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if xdg_runtime:
        return Path(xdg_runtime).expanduser() / APP_NAME
    xdg_state = os.environ.get("XDG_STATE_HOME")
    state_home = Path(xdg_state).expanduser() if xdg_state else Path.home() / ".local" / "state"
    return state_home / APP_NAME / "runtime"


def ensure_runtime_dir() -> Path:
    runtime = runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    if runtime.is_symlink() or not runtime.is_dir():
        raise OSError(f"Runtime path is not a private directory: {runtime}")
    runtime.chmod(0o700)
    return runtime


def state_path() -> Path:
    return runtime_dir() / "state.json"


def socket_path() -> Path:
    return runtime_dir() / "kitty.sock"


def log_path() -> Path:
    return runtime_dir() / "kitty.log"


def minimal_runtime_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "pid": state.get("pid"),
        "socket": state.get("socket"),
        "started_at": state.get("started_at"),
    }


def migrate_legacy_state(state: Any) -> Any:
    if isinstance(state, dict) and state.get("schema_version") == LEGACY_STATE_SCHEMA_VERSION:
        return minimal_runtime_state(state)
    return state


def validate_state_schema(state: Any, path: Path | None = None) -> dict[str, Any]:
    location = f" in {path}" if path else ""
    if not isinstance(state, dict):
        raise CliError(f"Invalid kitty-use state{location}: expected a JSON object")

    errors: list[str] = []

    def require(key: str, predicate: Any, description: str) -> None:
        value = state.get(key)
        if not predicate(value):
            errors.append(f"{key}: expected {description}")

    require("schema_version", lambda value: value == STATE_SCHEMA_VERSION, str(STATE_SCHEMA_VERSION))
    require("pid", is_plain_int, "integer")
    require("socket", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("started_at", is_number, "number")

    if errors:
        details = "\n  - ".join(errors)
        raise CliError(f"Invalid kitty-use state{location}:\n  - {details}")
    return state


def load_state() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {}
    try:
        state = migrate_legacy_state(json.loads(path.read_text()))
        return validate_state_schema(state, path)
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError(
            f"Cannot read kitty-use runtime state from {path}: {exc}\n"
            "Run `kitty-use stop` to discard runtime state, then start again."
        ) from exc
    except CliError as exc:
        raise CliError(f"{exc}\nRun `kitty-use stop` to discard runtime state, then start again.") from exc


def open_runtime_log() -> BinaryIO:
    ensure_runtime_dir()
    path = log_path()
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    os.fchmod(descriptor, 0o600)
    return os.fdopen(descriptor, "wb")


def save_state(state: dict[str, Any]) -> None:
    ensure_runtime_dir()
    state = {"schema_version": STATE_SCHEMA_VERSION, **state}
    path = state_path()
    validate_state_schema(state, path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as state_file:
        state_file.write(json.dumps(state, indent=2, sort_keys=True) + "\n")


def cleanup_runtime_files() -> None:
    runtime = runtime_dir()
    try:
        entries = list(runtime.iterdir()) if runtime.exists() else []
    except OSError:
        entries = []
    for path in entries:
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError:
            pass
    try:
        runtime.rmdir()
    except OSError:
        pass
