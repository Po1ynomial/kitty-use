import json
import time
from typing import Any

from kitty_use.kitty import controller_running, refresh_target_metadata
from kitty_use.state import load_state, save_state
from kitty_use.values import is_plain_int, number_or_none, plain_int_or_none


def human_age(timestamp: float) -> str:
    try:
        seconds = max(0, int(time.time() - timestamp))
    except (OverflowError, ValueError):
        return "unknown age"
    if seconds < 60:
        return f"{seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h {minutes % 60}m ago"
    days = hours // 24
    return f"{days}d {hours % 24}h ago"


def started_label(state: dict[str, Any]) -> str | None:
    started_at = number_or_none(state.get("started_at"))
    if started_at is None:
        return None
    try:
        started_text = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started_at))
    except (OverflowError, ValueError):
        return None
    return f"{started_text} ({human_age(started_at)})"


def renderer_label(state: dict[str, Any]) -> str | None:
    backend = state.get("backend")
    if backend == "panel":
        return "Kitty panel"
    if backend == "window":
        return "Kitty window"
    if isinstance(backend, str) and backend:
        return backend
    return None


def visibility_label(state: dict[str, Any]) -> str | None:
    panel_visible = state.get("panel_visible")
    if isinstance(panel_visible, bool):
        return "visible" if panel_visible else "hidden"
    visible_mode = state.get("visible_mode")
    if isinstance(visible_mode, bool):
        return "visible" if visible_mode else "hidden"
    return None


def terminal_size(state: dict[str, Any]) -> tuple[int, int] | None:
    columns = plain_int_or_none(state.get("target_columns")) or plain_int_or_none(state.get("cols"))
    rows = plain_int_or_none(state.get("target_lines")) or plain_int_or_none(state.get("rows"))
    if columns is None or rows is None:
        return None
    return columns, rows


def config_label(state: dict[str, Any]) -> str | None:
    mode = state.get("config_mode")
    config = state.get("config")
    if mode == "user":
        return "user config"
    if mode == "isolated":
        return "isolated (--config NONE)"
    if mode == "explicit":
        return f"explicit ({config})" if isinstance(config, str) and config else "explicit"
    return None


def status_payload(state: dict[str, Any], *, running: bool) -> dict[str, Any]:
    daemon_state = "running" if running else "stale" if state else "not_running"
    payload: dict[str, Any] = {"state": daemon_state}

    renderer = renderer_label(state)
    if renderer:
        payload["renderer"] = renderer
    started_at = number_or_none(state.get("started_at"))
    if started_at is not None:
        payload["started_at"] = started_at
        payload["started"] = started_label(state)
    visibility = visibility_label(state)
    if visibility:
        payload["visibility"] = visibility

    terminal: dict[str, Any] = {}
    title = state.get("target_title")
    if isinstance(title, str) and title:
        terminal["title"] = title
    size = terminal_size(state)
    if size:
        columns, rows = size
        terminal["size"] = {"columns": columns, "rows": rows}
    cwd = state.get("target_cwd")
    if isinstance(cwd, str) and cwd:
        terminal["cwd"] = cwd
    shell = state.get("target_shell")
    if isinstance(shell, str) and shell:
        terminal["command"] = shell
    config = config_label(state)
    if config:
        terminal["config"] = config
    if terminal:
        payload["terminal"] = terminal
    return payload


def print_field(label: str, value: str) -> None:
    print(f"  {label:<10} {value}")


def print_status(title: str, state: dict[str, Any], *, running: bool, as_json: bool = False) -> None:
    payload = status_payload(state, running=running)
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return

    print(title)
    print()
    print("Daemon")
    daemon_state = payload["state"]
    if daemon_state == "stale":
        print_field("state", "stale state (saved daemon is not responding)")
        print_field("hint", "run `kitty-use start --restart` or `kitty-use stop`")
    elif daemon_state == "not_running":
        print_field("state", "not running")
    else:
        print_field("state", daemon_state)
    if "renderer" in payload:
        print_field("renderer", payload["renderer"])
    if "started" in payload:
        print_field("started", payload["started"])
    if "visibility" in payload:
        print_field("visibility", payload["visibility"])

    terminal = payload.get("terminal")
    if isinstance(terminal, dict):
        print()
        print("Terminal")
        title_value = terminal.get("title")
        if isinstance(title_value, str):
            print_field("title", title_value)
        size = terminal.get("size")
        if isinstance(size, dict):
            columns = size.get("columns")
            rows = size.get("rows")
            if is_plain_int(columns) and is_plain_int(rows):
                print_field("size", f"{columns} × {rows} cells")
        cwd = terminal.get("cwd")
        if isinstance(cwd, str):
            print_field("cwd", cwd)
        command = terminal.get("command")
        if isinstance(command, str):
            print_field("command", command)
        config = terminal.get("config")
        if isinstance(config, str):
            print_field("config", config)


def status(args: Any) -> None:
    state = load_state()
    running = controller_running(state)
    if running:
        state = refresh_target_metadata(state)
        save_state(state)
        running = bool(state.get("target_exists"))
    print_status("kitty-use status", state, running=running, as_json=args.json)
