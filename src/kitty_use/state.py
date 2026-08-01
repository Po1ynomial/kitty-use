import json
import os
import shutil
from pathlib import Path
from typing import Any

from kitty_use.constants import APP_NAME, STATE_SCHEMA_VERSION, VALID_BACKENDS, VALID_CONFIG_MODES
from kitty_use.errors import CliError
from kitty_use.values import is_number, is_plain_int


def runtime_dir() -> Path:
    xdg_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if xdg_runtime:
        return Path(xdg_runtime).expanduser() / APP_NAME
    xdg_state = os.environ.get("XDG_STATE_HOME")
    state_home = Path(xdg_state).expanduser() if xdg_state else Path.home() / ".local" / "state"
    return state_home / APP_NAME / "runtime"


def state_path() -> Path:
    return runtime_dir() / "state.json"


def socket_path() -> Path:
    return runtime_dir() / "kitty.sock"


def validate_state_schema(state: Any, path: Path | None = None) -> dict[str, Any]:
    location = f" in {path}" if path else ""
    if not isinstance(state, dict):
        raise CliError(f"Invalid kitty-use state{location}: expected a JSON object")

    errors: list[str] = []

    def require(key: str, predicate: Any, description: str) -> None:
        value = state.get(key)
        if not predicate(value):
            errors.append(f"{key}: expected {description}")

    def optional(key: str, predicate: Any, description: str) -> None:
        if key in state and not predicate(state.get(key)):
            errors.append(f"{key}: expected {description}")

    require("schema_version", lambda value: value == STATE_SCHEMA_VERSION, str(STATE_SCHEMA_VERSION))
    require("pid", is_plain_int, "integer")
    require("socket", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("runtime_dir", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("log_path", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("started_at", is_number, "number")
    require("backend", lambda value: value in VALID_BACKENDS, "'panel' or 'window'")
    require("config_mode", lambda value: value in VALID_CONFIG_MODES, "'user', 'isolated', or 'explicit'")
    require("initial_cwd", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("initial_shell", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("initial_columns", is_plain_int, "integer")
    require("initial_lines", is_plain_int, "integer")
    require("visible_mode", lambda value: isinstance(value, bool), "boolean")

    if state.get("backend") == "panel":
        require("margin_left", is_plain_int, "integer")
        require("margin_top", is_plain_int, "integer")
        require("sliver_px", is_plain_int, "integer")
    else:
        optional("margin_left", is_plain_int, "integer")
        optional("margin_top", is_plain_int, "integer")
        optional("sliver_px", is_plain_int, "integer")

    optional("config", lambda value: value is None or isinstance(value, str), "string or null")
    optional("controller_initial_window_id", is_plain_int, "integer")
    optional("created_window_id", is_plain_int, "integer")
    optional("os_window_title", lambda value: value is None or isinstance(value, str), "string or null")
    optional("has_current_window", lambda value: isinstance(value, bool), "boolean")
    optional("current_os_window_id", is_plain_int, "integer")
    optional("platform_window_id", is_plain_int, "integer")
    optional("current_tab_id", is_plain_int, "integer")
    optional("current_tab_title", lambda value: value is None or isinstance(value, str), "string or null")
    optional("current_window_id", is_plain_int, "integer")
    optional("current_window_title", lambda value: value is None or isinstance(value, str), "string or null")
    optional("current_columns", is_plain_int, "integer")
    optional("current_lines", is_plain_int, "integer")
    optional("current_cwd", lambda value: value is None or isinstance(value, str), "string or null")
    optional("last_refreshed_at", is_number, "number")
    optional("panel_visible", lambda value: isinstance(value, bool), "boolean")
    optional("last_visibility_change_at", is_number, "number")
    optional("last_positioned_at", is_number, "number")
    optional("offset_x", is_plain_int, "integer")
    optional("offset_y", is_plain_int, "integer")
    optional("last_axraised_at", is_number, "number")
    optional("last_visible_capture_at", is_number, "number")

    if errors:
        details = "\n  - ".join(errors)
        raise CliError(f"Invalid kitty-use state{location}:\n  - {details}")
    return state


def load_state() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text())
        return validate_state_schema(state, path)
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError(
            f"Cannot read kitty-use runtime state from {path}: {exc}\n"
            "Run `kitty-use stop` to discard runtime state, then start again."
        ) from exc
    except CliError as exc:
        raise CliError(f"{exc}\nRun `kitty-use stop` to discard runtime state, then start again.") from exc


def save_state(state: dict[str, Any]) -> None:
    runtime_dir().mkdir(parents=True, exist_ok=True)
    state = {"schema_version": STATE_SCHEMA_VERSION, **state}
    validate_state_schema(state, state_path())
    state_path().write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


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
