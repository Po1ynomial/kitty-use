import json
import subprocess
import time
from pathlib import Path
from typing import Any

from kitty_use.constants import DEFAULT_START_TIMEOUT
from kitty_use.errors import CliError
from kitty_use.process import require_tool, run_command
from kitty_use.state import load_state, save_state


def normalize_socket(path_or_addr: str) -> str:
    if ":" in path_or_addr and not path_or_addr.startswith("/"):
        return path_or_addr
    return f"unix:{path_or_addr}"


def socket_file_from_address(address: str) -> Path | None:
    if not address.startswith("unix:"):
        return None
    path = address.removeprefix("unix:")
    if path.startswith("@"):
        return None
    return Path(path)


def kitty_to(socket: str, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    require_tool("kitten")
    return run_command(["kitten", "@", "--to", socket, *args], check=check)


def wait_for_kitty(socket: str) -> None:
    deadline = time.monotonic() + DEFAULT_START_TIMEOUT
    last_error = ""
    while time.monotonic() < deadline:
        result = kitty_to(socket, ["ls"], check=False)
        if result.returncode == 0:
            return
        last_error = result.stderr.strip() or result.stdout.strip()
        time.sleep(0.1)
    raise CliError(f"Kitty did not become controllable within {DEFAULT_START_TIMEOUT:.1f}s. Last error: {last_error}")


def load_kitty_tree(socket: str) -> list[dict[str, Any]]:
    result = kitty_to(socket, ["ls"])
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise CliError(f"Cannot parse kitten @ ls JSON: {exc}") from exc
    if not isinstance(data, list):
        raise CliError("Unexpected kitten @ ls JSON shape")
    return data


def find_window(tree: list[dict[str, Any]], window_id: int) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for os_window in tree:
        for tab in os_window.get("tabs", []):
            for window in tab.get("windows", []):
                if window.get("id") == window_id:
                    return os_window, window
    return None


def refresh_target_metadata(state: dict[str, Any], *, timeout: float = 0.0) -> dict[str, Any]:
    socket = state.get("socket")
    target_id = state.get("target_window_id")
    if not isinstance(socket, str) or not isinstance(target_id, int):
        return state

    deadline = time.monotonic() + timeout
    while True:
        tree = load_kitty_tree(socket)
        found = find_window(tree, target_id)
        if found:
            os_window, window = found
            state.update(
                {
                    "target_exists": True,
                    "platform_window_id": os_window.get("platform_window_id"),
                    "target_title": window.get("title") or state.get("target_title"),
                    "target_columns": window.get("columns"),
                    "target_lines": window.get("lines"),
                    "last_refreshed_at": time.time(),
                }
            )
            return state
        if time.monotonic() >= deadline:
            state.update({"target_exists": False, "last_refreshed_at": time.time()})
            return state
        time.sleep(0.1)


def controller_running(state: dict[str, Any]) -> bool:
    socket = state.get("socket")
    if not isinstance(socket, str):
        return False
    return kitty_to(socket, ["ls"], check=False).returncode == 0


def require_daemon_state() -> dict[str, Any]:
    state = load_state()
    if not controller_running(state):
        raise CliError("No running kitty-use daemon. Run `kitty-use start` first.")
    state = refresh_target_metadata(state)
    if not state.get("target_exists"):
        raise CliError("No managed Kitty panel. Run `kitty-use start --restart`.")
    save_state(state)
    return state
