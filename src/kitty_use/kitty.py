import json
import subprocess
import time
from pathlib import Path
from typing import Any

from kitty_use.constants import DEFAULT_START_TIMEOUT
from kitty_use.errors import CliError
from kitty_use.process import require_tool, run_command
from kitty_use.state import load_state, save_state
from kitty_use.values import plain_int_or_none

KittyContext = tuple[dict[str, Any], dict[str, Any], dict[str, Any]]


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
    return [item for item in data if isinstance(item, dict)]


def tab_list(os_window: dict[str, Any]) -> list[dict[str, Any]]:
    tabs = os_window.get("tabs")
    return [tab for tab in tabs if isinstance(tab, dict)] if isinstance(tabs, list) else []


def window_list(tab: dict[str, Any]) -> list[dict[str, Any]]:
    windows = tab.get("windows")
    return [window for window in windows if isinstance(window, dict)] if isinstance(windows, list) else []


def first_marked(items: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    for item in items:
        value = item.get(key)
        if isinstance(value, bool) and value:
            return item
    return None


def active_os_window(tree: list[dict[str, Any]]) -> dict[str, Any] | None:
    return first_marked(tree, "is_active") or first_marked(tree, "is_focused") or first_marked(tree, "last_focused") or (tree[0] if tree else None)


def active_tab(os_window: dict[str, Any]) -> dict[str, Any] | None:
    tabs = tab_list(os_window)
    return first_marked(tabs, "is_active") or first_marked(tabs, "is_focused") or (tabs[0] if tabs else None)


def active_window(tab: dict[str, Any]) -> dict[str, Any] | None:
    windows = window_list(tab)
    return first_marked(windows, "is_active") or first_marked(windows, "is_focused") or (windows[0] if windows else None)


def current_context(tree: list[dict[str, Any]]) -> KittyContext | None:
    os_window = active_os_window(tree)
    if os_window is None:
        return None
    tab = active_tab(os_window)
    if tab is None:
        return None
    window = active_window(tab)
    if window is None:
        return None
    return os_window, tab, window


def newest_window_id(socket: str) -> int:
    tree = load_kitty_tree(socket)
    windows: list[dict[str, Any]] = []
    for os_window in tree:
        for tab in tab_list(os_window):
            windows.extend(window_list(tab))
    if not windows:
        raise CliError("Kitty started but no terminal window was reported")
    newest = max(windows, key=sortable_window_time)
    window_id = newest.get("id")
    if not isinstance(window_id, int):
        raise CliError("Kitty reported a window without an integer id")
    return window_id


def sortable_window_time(window: dict[str, Any]) -> int:
    value = window.get("created_at") or window.get("id") or 0
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdecimal():
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def refresh_current_metadata(state: dict[str, Any], *, timeout: float = 0.0) -> dict[str, Any]:
    socket = state.get("socket")
    if not isinstance(socket, str):
        return state

    deadline = time.monotonic() + timeout
    while True:
        tree = load_kitty_tree(socket)
        context = current_context(tree)
        if context:
            os_window, tab, window = context
            state.update(
                {
                    "has_current_window": True,
                    "current_os_window_id": plain_int_or_none(os_window.get("id")),
                    "platform_window_id": plain_int_or_none(os_window.get("platform_window_id")),
                    "current_tab_id": plain_int_or_none(tab.get("id")),
                    "current_tab_title": tab.get("title") or state.get("current_tab_title"),
                    "current_window_id": plain_int_or_none(window.get("id")),
                    "current_window_title": window.get("title") or state.get("current_window_title"),
                    "current_columns": plain_int_or_none(window.get("columns")),
                    "current_lines": plain_int_or_none(window.get("lines")),
                    "current_cwd": window.get("cwd") or state.get("current_cwd"),
                    "last_refreshed_at": time.time(),
                }
            )
            return state
        if time.monotonic() >= deadline:
            state.update({"has_current_window": False, "last_refreshed_at": time.time()})
            return state
        time.sleep(0.1)


def controller_running(state: dict[str, Any]) -> bool:
    socket = state.get("socket")
    if not isinstance(socket, str):
        return False
    return kitty_to(socket, ["ls"], check=False).returncode == 0


def require_controller_state() -> dict[str, Any]:
    state = load_state()
    if not controller_running(state):
        raise CliError("No running kitty-use instance. Run `kitty-use start` first.")
    state = refresh_current_metadata(state)
    if not state.get("has_current_window"):
        raise CliError("The controlled Kitty instance has no current window. Run `kitty-use start --restart`.")
    save_state(state)
    return state
