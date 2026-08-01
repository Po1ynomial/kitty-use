import json
import platform
import time
from pathlib import Path
from typing import Any

from kitty_use.errors import CliError
from kitty_use.kitty import controller_running, current_context, load_kitty_tree, refresh_current_metadata, tab_list, window_list
from kitty_use.macos import window_bounds, window_partly_visible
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
        return "Kitty OS window"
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


def string_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def bool_or_none(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def basename(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    name = Path(value).name
    return name or value


def prune_none(value: Any) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            pruned = prune_none(item)
            if pruned is not None and pruned != {} and pruned != []:
                result[key] = pruned
        return result
    if isinstance(value, list):
        return [pruned for item in value if (pruned := prune_none(item)) not in ({}, [])]
    return value


def geometry_payload(platform_window_id: int | None) -> dict[str, Any] | None:
    if platform.system() != "Darwin" or platform_window_id is None:
        return None
    try:
        x, y, width, height = window_bounds(platform_window_id)
        return {
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "partly_visible": window_partly_visible(platform_window_id),
        }
    except CliError as exc:
        return {"error": str(exc)}


def process_payload(process: dict[str, Any]) -> dict[str, Any]:
    cmdline = process.get("cmdline")
    command = basename(cmdline[0]) if isinstance(cmdline, list) and cmdline else None
    return prune_none(
        {
            "pid": plain_int_or_none(process.get("pid")),
            "cwd": string_or_none(process.get("cwd")),
            "command": command,
            "argc": len(cmdline) if isinstance(cmdline, list) else None,
        }
    )


def window_payload(window: dict[str, Any]) -> dict[str, Any]:
    foreground = window.get("foreground_processes")
    processes = [process_payload(process) for process in foreground if isinstance(process, dict)] if isinstance(foreground, list) else None
    return prune_none(
        {
            "id": plain_int_or_none(window.get("id")),
            "title": string_or_none(window.get("title")),
            "cwd": string_or_none(window.get("cwd")),
            "columns": plain_int_or_none(window.get("columns")),
            "lines": plain_int_or_none(window.get("lines")),
            "at_prompt": bool_or_none(window.get("at_prompt")),
            "in_alternate_screen": bool_or_none(window.get("in_alternate_screen")),
            "is_active": bool_or_none(window.get("is_active")),
            "is_focused": bool_or_none(window.get("is_focused")),
            "needs_attention": bool_or_none(window.get("needs_attention")),
            "last_cmd_exit_status": plain_int_or_none(window.get("last_cmd_exit_status")),
            "foreground_processes": processes,
        }
    )


def tab_payload(tab: dict[str, Any]) -> dict[str, Any]:
    return prune_none(
        {
            "id": plain_int_or_none(tab.get("id")),
            "title": string_or_none(tab.get("title")),
            "layout": string_or_none(tab.get("layout")),
            "is_active": bool_or_none(tab.get("is_active")),
            "is_focused": bool_or_none(tab.get("is_focused")),
            "windows": [window_payload(window) for window in window_list(tab)],
        }
    )


def os_window_payload(os_window: dict[str, Any]) -> dict[str, Any]:
    platform_window_id = plain_int_or_none(os_window.get("platform_window_id"))
    return prune_none(
        {
            "id": plain_int_or_none(os_window.get("id")),
            "platform_window_id": platform_window_id,
            "is_active": bool_or_none(os_window.get("is_active")),
            "is_focused": bool_or_none(os_window.get("is_focused")),
            "last_focused": bool_or_none(os_window.get("last_focused")),
            "geometry": geometry_payload(platform_window_id),
            "tabs": [tab_payload(tab) for tab in tab_list(os_window)],
        }
    )


def instance_payload(state: dict[str, Any], *, running: bool) -> dict[str, Any] | None:
    socket = state.get("socket")
    if not running or not isinstance(socket, str):
        return None
    tree = load_kitty_tree(socket)
    context = current_context(tree)
    current: dict[str, Any] | None = None
    if context:
        os_window, tab, window = context
        current = prune_none(
            {
                "os_window_id": plain_int_or_none(os_window.get("id")),
                "platform_window_id": plain_int_or_none(os_window.get("platform_window_id")),
                "tab_id": plain_int_or_none(tab.get("id")),
                "window_id": plain_int_or_none(window.get("id")),
            }
        )
    return prune_none({"current": current, "os_windows": [os_window_payload(os_window) for os_window in tree]})


def current_payload(state: dict[str, Any]) -> dict[str, Any] | None:
    if not state.get("has_current_window"):
        return None
    window: dict[str, Any] = {}
    title = string_or_none(state.get("current_window_title"))
    if title:
        window["title"] = title
    columns = plain_int_or_none(state.get("current_columns"))
    lines = plain_int_or_none(state.get("current_lines"))
    if columns is not None and lines is not None:
        window["size"] = {"columns": columns, "lines": lines}
    cwd = string_or_none(state.get("current_cwd"))
    if cwd:
        window["cwd"] = cwd
    return prune_none(
        {
            "os_window": {
                "id": plain_int_or_none(state.get("current_os_window_id")),
                "platform_window_id": plain_int_or_none(state.get("platform_window_id")),
            },
            "tab": {"id": plain_int_or_none(state.get("current_tab_id")), "title": string_or_none(state.get("current_tab_title"))},
            "window": {"id": plain_int_or_none(state.get("current_window_id")), **window},
        }
    )


def initial_payload(state: dict[str, Any]) -> dict[str, Any] | None:
    payload = prune_none(
        {
            "cwd": string_or_none(state.get("initial_cwd")),
            "command": string_or_none(state.get("initial_shell")),
            "size": {
                "columns": plain_int_or_none(state.get("initial_columns")),
                "lines": plain_int_or_none(state.get("initial_lines")),
            },
            "config": config_label(state),
        }
    )
    return payload if payload else None


def status_payload(state: dict[str, Any], *, running: bool, verbose: bool = False) -> dict[str, Any]:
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

    current = current_payload(state)
    if current:
        payload["current"] = current
    initial = initial_payload(state)
    if initial:
        payload["initial"] = initial

    if verbose:
        try:
            instance = instance_payload(state, running=running)
        except CliError as exc:
            instance = {"error": str(exc)}
        if instance:
            payload["instance"] = instance
    return payload


def print_field(label: str, value: str) -> None:
    print(f"  {label:<10} {value}")


def yes_no(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "unknown"


def print_optional_field(label: str, value: Any) -> None:
    if value is not None:
        print_field(label, str(value))


def size_label(value: dict[str, Any]) -> str | None:
    columns = value.get("columns")
    lines = value.get("lines")
    if is_plain_int(columns) and is_plain_int(lines):
        return f"{columns} × {lines} cells"
    return None


def print_status(title: str, state: dict[str, Any], *, running: bool, as_json: bool = False, verbose: bool = False) -> None:
    payload = status_payload(state, running=running, verbose=verbose)
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return

    print(title)
    print()
    print("Instance")
    daemon_state = payload["state"]
    if daemon_state == "stale":
        print_field("state", "stale state (saved instance is not responding)")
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

    print_current(payload.get("current"))
    print_initial(payload.get("initial"))
    if verbose:
        print_instance_tree(payload.get("instance"))


def print_current(current: Any) -> None:
    if not isinstance(current, dict):
        return
    print()
    print("Current")
    os_window = current.get("os_window")
    if isinstance(os_window, dict):
        os_id = os_window.get("id")
        platform_id = os_window.get("platform_window_id")
        parts = []
        if os_id is not None:
            parts.append(str(os_id))
        if platform_id is not None:
            parts.append(f"platform {platform_id}")
        if parts:
            print_field("os window", ", ".join(parts))
    tab = current.get("tab")
    if isinstance(tab, dict):
        label = id_title_label(tab)
        if label:
            print_field("tab", label)
    window = current.get("window")
    if isinstance(window, dict):
        label = id_title_label(window)
        if label:
            print_field("window", label)
        size = window.get("size")
        if isinstance(size, dict):
            label = size_label(size)
            if label:
                print_field("size", label)
        print_optional_field("cwd", window.get("cwd"))


def print_initial(initial: Any) -> None:
    if not isinstance(initial, dict):
        return
    print()
    print("Initial command")
    print_optional_field("cwd", initial.get("cwd"))
    print_optional_field("command", initial.get("command"))
    size = initial.get("size")
    if isinstance(size, dict):
        label = size_label(size)
        if label:
            print_field("size", label)
    print_optional_field("config", initial.get("config"))


def id_title_label(item: dict[str, Any]) -> str | None:
    item_id = item.get("id")
    title = item.get("title")
    if item_id is not None and title:
        return f"{item_id} {title}"
    if item_id is not None:
        return str(item_id)
    if title:
        return str(title)
    return None


def print_instance_tree(instance: Any) -> None:
    if not isinstance(instance, dict):
        return
    error = instance.get("error")
    if isinstance(error, str):
        print()
        print("Kitty instance")
        print_field("error", error)
        return
    print()
    print("Kitty instance")
    os_windows = instance.get("os_windows")
    if not isinstance(os_windows, list):
        return
    for os_window in os_windows:
        if isinstance(os_window, dict):
            print_os_window_tree(os_window)


def marker(active: Any, focused: Any) -> str:
    if active and focused:
        return "*+"
    if active:
        return "* "
    if focused:
        return "+ "
    return "  "


def print_os_window_tree(os_window: dict[str, Any]) -> None:
    os_id = os_window.get("id")
    platform_id = os_window.get("platform_window_id")
    label = f"{marker(os_window.get('is_active'), os_window.get('is_focused'))}OS window {os_id}"
    if platform_id is not None:
        label += f" platform={platform_id}"
    geometry = os_window.get("geometry")
    if isinstance(geometry, dict) and "error" not in geometry:
        x = geometry.get("x")
        y = geometry.get("y")
        width = geometry.get("width")
        height = geometry.get("height")
        if all(is_plain_int(part) for part in [x, y, width, height]):
            label += f" {width}×{height}@{x},{y}"
        visible = geometry.get("partly_visible")
        if isinstance(visible, bool):
            label += f" visible={yes_no(visible)}"
    print(label)
    tabs = os_window.get("tabs")
    if isinstance(tabs, list):
        for tab in tabs:
            if isinstance(tab, dict):
                print_tab_tree(tab)


def print_tab_tree(tab: dict[str, Any]) -> None:
    tab_id = tab.get("id")
    label = f"    {marker(tab.get('is_active'), tab.get('is_focused'))}tab {tab_id}"
    title = tab.get("title")
    if title:
        label += f" {title}"
    layout = tab.get("layout")
    if layout:
        label += f" layout={layout}"
    print(label)
    windows = tab.get("windows")
    if isinstance(windows, list):
        for window in windows:
            if isinstance(window, dict):
                print_window_tree(window)


def print_window_tree(window: dict[str, Any]) -> None:
    window_id = window.get("id")
    label = f"        {marker(window.get('is_active'), window.get('is_focused'))}window {window_id}"
    title = window.get("title")
    if title:
        label += f" {title}"
    columns = window.get("columns")
    lines = window.get("lines")
    if is_plain_int(columns) and is_plain_int(lines):
        label += f" {columns}×{lines}"
    prompt = window.get("at_prompt")
    if isinstance(prompt, bool):
        label += f" prompt={yes_no(prompt)}"
    alt = window.get("in_alternate_screen")
    if isinstance(alt, bool):
        label += f" alt={yes_no(alt)}"
    print(label)
    foreground = window.get("foreground_processes")
    if isinstance(foreground, list):
        for process in foreground:
            if isinstance(process, dict):
                print(f"          process {process_label(process)}")


def process_label(process: dict[str, Any]) -> str:
    pid = process.get("pid")
    command = process.get("command") or "unknown"
    argc = process.get("argc")
    cwd = process.get("cwd")
    parts = []
    if is_plain_int(pid):
        parts.append(str(pid))
    parts.append(str(command))
    if is_plain_int(argc):
        parts.append(f"argc={argc}")
    if isinstance(cwd, str) and cwd:
        parts.append(f"cwd={cwd}")
    return " ".join(parts)


def status(args: Any) -> None:
    state = load_state()
    running = controller_running(state)
    if running:
        state = refresh_current_metadata(state)
        save_state(state)
        running = bool(state.get("has_current_window"))
    print_status("kitty-use status", state, running=running, as_json=args.json, verbose=args.verbose)
