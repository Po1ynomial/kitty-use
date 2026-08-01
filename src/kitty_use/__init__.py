import argparse
import ctypes
import json
import math
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

APP_NAME = "kitty-use"
STATE_SCHEMA_VERSION = 1
EXPECTED_RUNTIME_FILES = {"state.json", "kitty.sock", "kitty-panel.log"}
VALID_CONFIG_MODES = {"user", "isolated", "explicit"}
DEFAULT_TARGET_TITLE = "kitty-use-target"
DEFAULT_START_TIMEOUT = 5.0
DEFAULT_WAIT_SECONDS = 0.35
DEFAULT_SCREENSHOT_SHOW_DELAY = 0.05
DEFAULT_SEND_SEGMENT_DELAY = 0.02
DEFAULT_PANEL_SLIVER_PX = 1
DEFAULT_PANEL_TOP = 120
DEFAULT_PANEL_VERTICAL_OFFSET_GUESS = 28
DEFAULT_VISIBLE_PANEL_LEFT = 120

SegmentKind = Literal["text", "key", "sleep"]
Segment = tuple[SegmentKind, str]

KEY_ALIASES = {
    "enter": "enter",
    "return": "enter",
    "esc": "escape",
    "escape": "escape",
    "tab": "tab",
    "backtab": "shift+tab",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "del": "delete",
    "insert": "insert",
    "ins": "insert",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pageup": "page_up",
    "page-up": "page_up",
    "page_up": "page_up",
    "pagedown": "page_down",
    "page-down": "page_down",
    "page_down": "page_down",
}


class CliError(RuntimeError):
    pass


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


def is_plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def plain_int_or_none(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def number_or_none(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (OverflowError, ValueError):
        return None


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
    require("backend", lambda value: value == "panel", "'panel'")
    require("config_mode", lambda value: value in VALID_CONFIG_MODES, "'user', 'isolated', or 'explicit'")
    require("target_window_id", is_plain_int, "integer")
    require("target_cwd", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("target_shell", lambda value: isinstance(value, str) and bool(value), "non-empty string")
    require("cols", is_plain_int, "integer")
    require("rows", is_plain_int, "integer")
    require("margin_left", is_plain_int, "integer")
    require("margin_top", is_plain_int, "integer")
    require("sliver_px", is_plain_int, "integer")
    require("visible_mode", lambda value: isinstance(value, bool), "boolean")

    optional("config", lambda value: value is None or isinstance(value, str), "string or null")
    optional("target_exists", lambda value: isinstance(value, bool), "boolean")
    optional("platform_window_id", is_plain_int, "integer")
    optional("target_title", lambda value: value is None or isinstance(value, str), "string or null")
    optional("target_columns", is_plain_int, "integer")
    optional("target_lines", is_plain_int, "integer")
    optional("last_refreshed_at", is_number, "number")
    optional("panel_visible", lambda value: isinstance(value, bool), "boolean")
    optional("last_visibility_change_at", is_number, "number")
    optional("last_positioned_at", is_number, "number")
    optional("offset_x", is_plain_int, "integer")
    optional("offset_y", is_plain_int, "integer")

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


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise CliError(f"Required executable not found on PATH: {name}")
    return path


def normalize_socket(path_or_addr: str) -> str:
    if ":" in path_or_addr and not path_or_addr.startswith("/"):
        return path_or_addr
    return f"unix:{path_or_addr}"


def run_command(args: list[str], *, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode != 0:
        command = " ".join(args)
        raise CliError(
            f"Command failed ({result.returncode}): {command}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result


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


def default_shell() -> str:
    return os.environ.get("SHELL") or shutil.which("zsh") or shutil.which("bash") or "sh"


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


def checked_int(value: float, label: str) -> int:
    try:
        return int(value)
    except (OverflowError, ValueError) as exc:
        raise CliError(f"Invalid display {label}: {value!r}") from exc


def main_display_bounds() -> tuple[int, int, int, int]:
    if platform.system() != "Darwin":
        return (0, 0, 2560, 1440)
    try:
        core_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        core_graphics.CGMainDisplayID.restype = ctypes.c_uint32
        core_graphics.CGDisplayBounds.argtypes = [ctypes.c_uint32]
        core_graphics.CGDisplayBounds.restype = CGRect
        display_id = core_graphics.CGMainDisplayID()
        bounds = core_graphics.CGDisplayBounds(display_id)
    except OSError as exc:
        raise CliError(f"Cannot load CoreGraphics for display bounds: {exc}") from exc
    return (
        checked_int(bounds.origin.x, "x"),
        checked_int(bounds.origin.y, "y"),
        checked_int(bounds.size.width, "width"),
        checked_int(bounds.size.height, "height"),
    )


def bottom_right_panel_position(offset_x: int = 0, offset_y: int = DEFAULT_PANEL_VERTICAL_OFFSET_GUESS) -> tuple[int, int]:
    display_x, display_y, display_width, display_height = main_display_bounds()
    return (
        display_x + display_width - DEFAULT_PANEL_SLIVER_PX - offset_x,
        display_y + display_height - DEFAULT_PANEL_SLIVER_PX - offset_y,
    )


def cf_number_to_int(core_foundation: ctypes.CDLL, number: int) -> int | None:
    value = ctypes.c_longlong()
    for number_type in (4, 9, 11):
        if core_foundation.CFNumberGetValue(number, number_type, ctypes.byref(value)):
            return value.value
    return None


def window_bounds(window_id: int) -> tuple[int, int, int, int]:
    if platform.system() != "Darwin":
        raise CliError("Window bounds lookup currently supports macOS only")
    try:
        core_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        core_foundation = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        key_window_number = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowNumber")
        key_window_bounds = ctypes.c_void_p.in_dll(core_graphics, "kCGWindowBounds")
    except OSError as exc:
        raise CliError(f"Cannot load CoreGraphics/CoreFoundation for window bounds: {exc}") from exc

    core_graphics.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    core_graphics.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
    core_graphics.CGRectMakeWithDictionaryRepresentation.argtypes = [ctypes.c_void_p, ctypes.POINTER(CGRect)]
    core_graphics.CGRectMakeWithDictionaryRepresentation.restype = ctypes.c_bool
    core_foundation.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    core_foundation.CFArrayGetCount.restype = ctypes.c_long
    core_foundation.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    core_foundation.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    core_foundation.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    core_foundation.CFDictionaryGetValue.restype = ctypes.c_void_p
    core_foundation.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p]
    core_foundation.CFNumberGetValue.restype = ctypes.c_bool
    core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
    core_foundation.CFRelease.restype = None

    window_info = core_graphics.CGWindowListCopyWindowInfo(0, 0)
    if not window_info:
        raise CliError("Cannot read macOS window list")
    try:
        count = core_foundation.CFArrayGetCount(window_info)
        for index in range(count):
            item = core_foundation.CFArrayGetValueAtIndex(window_info, index)
            if not item:
                continue
            number_ref = core_foundation.CFDictionaryGetValue(item, key_window_number)
            if not number_ref:
                continue
            found_id = cf_number_to_int(core_foundation, number_ref)
            if found_id != window_id:
                continue
            bounds_ref = core_foundation.CFDictionaryGetValue(item, key_window_bounds)
            if not bounds_ref:
                break
            rect = CGRect()
            if not core_graphics.CGRectMakeWithDictionaryRepresentation(bounds_ref, ctypes.byref(rect)):
                break
            return (
                checked_int(rect.origin.x, "window x"),
                checked_int(rect.origin.y, "window y"),
                checked_int(rect.size.width, "window width"),
                checked_int(rect.size.height, "window height"),
            )
    finally:
        core_foundation.CFRelease(window_info)
    raise CliError(f"Cannot find macOS bounds for window id {window_id}")


def default_panel_position(*, visible: bool) -> tuple[int, int]:
    if visible:
        return (DEFAULT_VISIBLE_PANEL_LEFT, DEFAULT_PANEL_TOP)
    return bottom_right_panel_position()


def socket_file_from_address(address: str) -> Path | None:
    if not address.startswith("unix:"):
        return None
    path = address.removeprefix("unix:")
    if path.startswith("@"):
        return None
    return Path(path)


def move_panel(state: dict[str, Any], margin_left: int, margin_top: int) -> dict[str, Any]:
    socket = state.get("socket")
    target_id = state.get("target_window_id")
    if not isinstance(socket, str) or not isinstance(target_id, int):
        return state
    result = kitty_to(
        socket,
        [
            "resize-os-window",
            "--match",
            f"id:{target_id}",
            "--action=os-panel",
            "--incremental",
            "edge=none",
            f"margin-left={margin_left}",
            f"margin-top={margin_top}",
        ],
        check=False,
    )
    if result.returncode == 0:
        state["margin_left"] = margin_left
        state["margin_top"] = margin_top
        state["last_positioned_at"] = time.time()
    return state


def set_panel_visibility(state: dict[str, Any], *, visible: bool) -> dict[str, Any]:
    socket = state.get("socket")
    target_id = state.get("target_window_id")
    if not isinstance(socket, str) or not isinstance(target_id, int):
        return state
    action = "show" if visible else "hide"
    result = kitty_to(socket, ["resize-os-window", "--match", f"id:{target_id}", "--action", action], check=False)
    if result.returncode == 0:
        state["panel_visible"] = visible
        state["last_visibility_change_at"] = time.time()
    return state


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


def find_initial_target_window(socket: str) -> int:
    tree = load_kitty_tree(socket)
    windows: list[dict[str, Any]] = []
    for os_window in tree:
        for tab in os_window.get("tabs", []):
            windows.extend(tab.get("windows", []))
    if not windows:
        raise CliError("Kitty started but no terminal window was reported")
    newest = max(windows, key=sortable_window_time)
    window_id = newest.get("id")
    if not isinstance(window_id, int):
        raise CliError("Kitty reported a target window without an integer id")
    return window_id


def start_panel_terminal(args: argparse.Namespace) -> dict[str, Any]:
    require_tool("kitten")

    runtime_dir().mkdir(parents=True, exist_ok=True)
    socket = normalize_socket(str(socket_path()))
    log_path = runtime_dir() / "kitty-panel.log"

    existing = kitty_to(socket, ["ls"], check=False)
    if existing.returncode == 0:
        raise CliError("A kitty-use daemon is already responding. Run `kitty-use stop` or `kitty-use start --restart`.")

    socket_file = socket_file_from_address(socket)
    if socket_file is not None and socket_file.exists():
        socket_file.unlink()

    margin_left, margin_top = default_panel_position(visible=args.visible)
    command = [
        "kitten",
        "panel",
        "--edge=none",
        "--layer=overlay",
        "--focus-policy=not-allowed",
        f"--lines={args.rows}",
        f"--columns={args.cols}",
        f"--margin-left={margin_left}",
        f"--margin-top={margin_top}",
        f"--listen-on={socket}",
        "-o",
        "allow_remote_control=socket-only",
    ]
    if args.config:
        command.extend(["--config", args.config])
    elif args.isolated:
        command.extend(["--config", "NONE"])
    command.append(args.shell)

    log_file = log_path.open("wb")
    process = subprocess.Popen(
        command,
        cwd=str(Path(args.cwd).resolve()),
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )

    wait_for_kitty(socket)
    target_window_id = find_initial_target_window(socket)
    state: dict[str, Any] = {
        "pid": process.pid,
        "socket": socket,
        "runtime_dir": str(runtime_dir()),
        "log_path": str(log_path),
        "started_at": time.time(),
        "backend": "panel",
        "config_mode": "explicit" if args.config else "isolated" if args.isolated else "user",
        "config": args.config,
        "target_window_id": target_window_id,
        "target_cwd": str(Path(args.cwd).resolve()),
        "target_shell": args.shell,
        "cols": args.cols,
        "rows": args.rows,
        "margin_left": margin_left,
        "margin_top": margin_top,
        "sliver_px": DEFAULT_PANEL_SLIVER_PX,
        "visible_mode": args.visible,
    }

    time.sleep(DEFAULT_WAIT_SECONDS)
    if not args.visible:
        state = set_panel_visibility(state, visible=False)
    else:
        state["panel_visible"] = True
    return refresh_target_metadata(state, timeout=DEFAULT_START_TIMEOUT)


def start_daemon(args: argparse.Namespace) -> None:
    try:
        state = load_state()
    except CliError:
        cleanup_runtime_files()
        state = {}

    if args.restart and controller_running(state):
        stop_daemon(args, quiet=True)
        state = {}

    if controller_running(state):
        state = refresh_target_metadata(state)
        if state.get("target_exists"):
            save_state(state)
            print_status("kitty-use already running", state, running=True, as_json=args.json)
            return
        stop_daemon(args, quiet=True)

    state = start_panel_terminal(args)
    save_state(state)
    print_status("kitty-use started", state, running=True, as_json=args.json)


def stop_daemon(_args: argparse.Namespace, *, quiet: bool = False) -> None:
    try:
        state = load_state()
    except CliError:
        cleanup_runtime_files()
        if not quiet:
            print("kitty-use runtime state discarded")
        return

    if not controller_running(state):
        cleanup_runtime_files()
        if not quiet:
            print("kitty-use not running")
        return

    socket = state["socket"]
    target_id = state.get("target_window_id")
    if isinstance(target_id, int):
        kitty_to(socket, ["close-window", "--match", f"id:{target_id}", "--ignore-no-match"], check=False)
    kitty_to(socket, ["close-window", "--match", "all", "--ignore-no-match"], check=False)

    pid = state.get("pid")
    if isinstance(pid, int):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError as exc:
            raise CliError(
                f"Cannot terminate saved Kitty process {pid}: {exc}\n"
                "The Kitty panel may still be running; close it manually or rerun `kitty-use stop`."
            ) from exc

    cleanup_runtime_files()
    if not quiet:
        print("kitty-use stopped")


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


def status(args: argparse.Namespace) -> None:
    state = load_state()
    running = controller_running(state)
    if running:
        state = refresh_target_metadata(state)
        save_state(state)
        running = bool(state.get("target_exists"))
    print_status("kitty-use status", state, running=running, as_json=args.json)


def parse_send_script(script: str) -> list[Segment]:
    segments: list[Segment] = []
    text_buffer: list[str] = []
    index = 0

    def flush_text() -> None:
        if text_buffer:
            segments.append(("text", "".join(text_buffer)))
            text_buffer.clear()

    while index < len(script):
        char = script[index]
        if char == "{" and index + 1 < len(script) and script[index + 1] == "{":
            text_buffer.append("{")
            index += 2
            continue
        if char == "}" and index + 1 < len(script) and script[index + 1] == "}":
            text_buffer.append("}")
            index += 2
            continue
        if char == "{":
            end = script.find("}", index + 1)
            if end == -1:
                raise CliError("Unclosed `{` in send script. Use `{{` for a literal brace.")
            token = script[index + 1 : end].strip()
            if not token:
                raise CliError("Empty `{}` token in send script")
            flush_text()
            if token.lower().startswith("sleep:"):
                duration = token.split(":", 1)[1].strip()
                if not duration:
                    raise CliError("Invalid {sleep:...} token: missing duration, e.g. {sleep:1.5}")
                segments.append(("sleep", duration))
            else:
                for key in token.split(","):
                    normalized = normalize_key(key.strip())
                    segments.append(("key", normalized))
            index = end + 1
            continue
        if char == "}":
            raise CliError("Unescaped `}` in send script. Use `}}` for a literal brace.")
        text_buffer.append(char)
        index += 1

    flush_text()
    return segments


def normalize_key(key: str) -> str:
    if not key:
        raise CliError("Empty key in send script")
    lower = key.lower()
    if lower in KEY_ALIASES:
        return KEY_ALIASES[lower]
    if lower.startswith(("ctrl+", "alt+", "shift+", "super+", "cmd+")):
        return lower
    if len(key) == 1:
        return key
    return lower


def parse_sleep_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as exc:
        raise CliError("Invalid {sleep:...} token: use non-negative seconds, e.g. {sleep:1.5}") from exc
    if not math.isfinite(seconds) or seconds < 0:
        raise CliError("Invalid {sleep:...} token: duration must be a finite non-negative number")
    return seconds


def send(args: argparse.Namespace) -> None:
    state = require_daemon_state()
    socket = state["socket"]
    match = f"id:{state['target_window_id']}"
    script = " ".join(args.script)
    if not script:
        return

    if args.literal:
        segments: list[Segment] = [("text", script)]
    else:
        segments = parse_send_script(script)

    for kind, value in segments:
        if kind == "text":
            kitty_to(socket, ["send-text", "--match", match, value])
        elif kind == "key":
            kitty_to(socket, ["send-key", "--match", match, value])
        elif kind == "sleep":
            time.sleep(parse_sleep_seconds(value))
        time.sleep(DEFAULT_SEND_SEGMENT_DELAY)


def output_file(value: str | None, default_name: str) -> Path:
    path = Path(value or default_name).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_text_snapshot(args: argparse.Namespace, *, ansi: bool) -> None:
    state = require_daemon_state()
    socket = state["socket"]
    match = f"id:{state['target_window_id']}"
    command = ["get-text", "--match", match, "--extent", args.extent]
    if ansi:
        command.append("--ansi")
    if args.cursor:
        command.append("--add-cursor")
    if args.preserve_wraps:
        command.append("--add-wrap-markers")
    result = kitty_to(socket, command)
    path = output_file(args.output, "screen.ansi" if ansi else "screen.txt")
    path.write_text(result.stdout)
    print(path)


def get_text(args: argparse.Namespace) -> None:
    write_text_snapshot(args, ansi=False)


def get_ansi(args: argparse.Namespace) -> None:
    write_text_snapshot(args, ansi=True)


def screenshot(args: argparse.Namespace) -> None:
    if platform.system() != "Darwin":
        raise CliError("Prototype screenshot backend currently supports macOS screencapture only")
    require_tool("screencapture")

    state = refresh_target_metadata(require_daemon_state(), timeout=DEFAULT_START_TIMEOUT)

    platform_window_id = state.get("platform_window_id")
    if not isinstance(platform_window_id, int):
        raise CliError(
            "Cannot find the macOS window id for the managed Kitty panel. "
            "Run `kitty-use status`; if the daemon looks stale, run `kitty-use start --restart`."
        )

    margin_left = state.get("margin_left")
    margin_top = state.get("margin_top")
    if not isinstance(margin_left, int) or not isinstance(margin_top, int):
        margin_left, margin_top = bottom_right_panel_position()
    actual_x, actual_y, _, _ = window_bounds(platform_window_id)
    offset_x = actual_x - margin_left
    offset_y = actual_y - margin_top
    corrected_left, corrected_top = bottom_right_panel_position(offset_x=offset_x, offset_y=offset_y)
    state["offset_x"] = offset_x
    state["offset_y"] = offset_y
    state = move_panel(state, corrected_left, corrected_top)
    state = set_panel_visibility(state, visible=True)
    time.sleep(DEFAULT_SCREENSHOT_SHOW_DELAY)
    state = refresh_target_metadata(state, timeout=DEFAULT_START_TIMEOUT)
    save_state(state)

    platform_window_id = state.get("platform_window_id")
    if not isinstance(platform_window_id, int):
        raise CliError(
            "Cannot find the macOS window id for the managed Kitty panel. "
            "Run `kitty-use status`; if the daemon looks stale, run `kitty-use start --restart`."
        )

    path = output_file(args.output, "screen.png")
    try:
        run_command(["screencapture", "-x", "-l", str(platform_window_id), str(path)])
    except CliError as exc:
        raise CliError(
            "screencapture failed. Run `kitty-use doctor` to verify Screen Recording permission. "
            "If permission was just granted, restart your terminal/app and try again. "
            "If doctor passes, run `kitty-use start --restart` to recreate the panel."
        ) from exc
    finally:
        if not state.get("visible_mode"):
            state = set_panel_visibility(state, visible=False)
            save_state(state)
    print(path)


def debug_ls(args: argparse.Namespace) -> None:
    state = require_daemon_state()
    result = kitty_to(state["socket"], ["ls"])
    if args.output:
        path = output_file(args.output, "kitty-ls.json")
        path.write_text(result.stdout)
        print(path)
    else:
        print(result.stdout, end="")


def short_command_output(args: list[str]) -> str | None:
    try:
        result = subprocess.run(
            args,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=2.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = (result.stdout or result.stderr).strip().splitlines()
    return output[0] if output else None


def tool_version(tool: str, path: str) -> str | None:
    if tool in {"kitty", "kitten"}:
        return short_command_output([path, "--version"])
    return None


def doctor(_args: argparse.Namespace) -> None:
    errors = 0
    warnings = 0

    def emit(
        status: Literal["ok", "warn", "error", "info"],
        label: str,
        value: str,
        details: list[str] | None = None,
    ) -> None:
        nonlocal errors, warnings
        symbols = {"ok": "✓", "warn": "!", "error": "✗", "info": "i"}
        if status == "error":
            errors += 1
        elif status == "warn":
            warnings += 1
        print(f"  {symbols[status]} {label:<15} {value}")
        for detail in details or []:
            print(f"    {'':<15} {detail}")

    def section(title: str) -> None:
        print()
        print(title)

    print("kitty-use doctor")

    section("System")
    emit("ok", "platform", platform.platform())
    emit("ok", "python", platform.python_version())

    section("Tools")
    tool_paths: dict[str, str | None] = {}
    for name in ["kitty", "kitten", "screencapture"]:
        path = shutil.which(name)
        tool_paths[name] = path
        if path:
            version = tool_version(name, path)
            value = path if not version else f"{path} ({version})"
            emit("ok", name, value)
        else:
            emit("error", name, "not found on PATH")

    section("Runtime state")
    runtime = runtime_dir()
    try:
        runtime.mkdir(parents=True, exist_ok=True)
        probe = runtime / ".doctor-write-test"
        probe.write_text("ok")
        probe.unlink()
        emit("ok", "runtime dir", str(runtime))
        emit("ok", "writable", "yes")
    except OSError as exc:
        emit("error", "runtime dir", str(runtime), [str(exc)])

    state: dict[str, Any] | None = None
    state_file = state_path()
    try:
        entries = sorted(path.name for path in runtime.iterdir()) if runtime.exists() else []
    except OSError as exc:
        entries = []
        emit("error", "contents", "cannot list runtime directory", [str(exc)])

    unknown = [name for name in entries if name not in EXPECTED_RUNTIME_FILES]
    if unknown:
        emit("error", "contents", "not clean", [f"unknown file: {name}" for name in unknown])
    elif state_file.exists():
        try:
            loaded = json.loads(state_file.read_text())
            state = validate_state_schema(loaded, state_file)
            extra = [name for name in entries if name != "state.json"]
            detail = "recognized runtime files present" if extra else "only state.json present"
            emit("ok", "state schema", f"valid schema_version={STATE_SCHEMA_VERSION}", [detail])
        except (OSError, json.JSONDecodeError, CliError) as exc:
            emit("error", "state schema", "invalid", [str(exc)])
    elif entries:
        emit("error", "contents", "stale files without state.json", entries)
    else:
        emit("ok", "contents", "empty")

    if state:
        if controller_running(state):
            refreshed = refresh_target_metadata(dict(state))
            platform_window_id = refreshed.get("platform_window_id")
            target_window_id = refreshed.get("target_window_id")
            emit("ok", "daemon", "running")
            if isinstance(target_window_id, int):
                value = f"window id {target_window_id}"
                if isinstance(platform_window_id, int):
                    value += f", platform window id {platform_window_id}"
                emit("ok", "target panel", value)
        else:
            emit("warn", "daemon", "not running", ["state.json exists but the saved Kitty socket is not responding"])
    else:
        emit("info", "daemon", "not running")

    section("Screenshot permission")
    if _args.skip_screen_check:
        emit("info", "screencapture", "skipped by --skip-screen-check")
    elif platform.system() != "Darwin":
        emit("error", "backend", "unsupported", ["screenshots currently require macOS screencapture"])
    elif not tool_paths.get("screencapture"):
        emit("error", "screencapture", "not found on PATH")
    else:
        emit(
            "info",
            "checking",
            "capturing a temporary 1×1 pixel",
            ["macOS may ask for Screen Recording permission"],
        )
        display_x, display_y, _, _ = main_display_bounds()
        test_path = runtime / "doctor-screencapture.png"
        result = run_command(
            ["screencapture", "-x", "-R", f"{display_x},{display_y},1,1", str(test_path)],
            check=False,
        )
        try:
            if result.returncode == 0 and test_path.exists() and test_path.stat().st_size > 0:
                emit("ok", "screencapture", "permission works")
            else:
                details = [line for line in [result.stderr.strip(), result.stdout.strip()] if line]
                if not details:
                    details = ["no image was written"]
                emit(
                    "error",
                    "screencapture",
                    "capture failed",
                    [
                        *details,
                        "Grant Screen Recording permission to your terminal/app, then rerun doctor.",
                    ],
                )
        finally:
            try:
                if test_path.exists():
                    test_path.unlink()
            except OSError:
                pass

    print()
    if errors:
        print(f"Result: FAIL ({errors} error{'s' if errors != 1 else ''}, {warnings} warning{'s' if warnings != 1 else ''})")
        sys.stdout.flush()
        raise CliError("doctor found blocking problems")
    if warnings:
        print(f"Result: OK with {warnings} warning{'s' if warnings != 1 else ''}")
    else:
        print("Result: OK")


def add_start_config_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--config", help="Optional kitty.conf to load; default is Kitty's normal user config search")
    group.add_argument("--isolated", action="store_true", help="Use --config NONE instead of Kitty's normal user config")


def add_output_arg(parser: argparse.ArgumentParser, default_name: str) -> None:
    parser.add_argument("-o", "--output", help=f"Output file; defaults to ./{default_name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Daemon-first Kitty real-render harness CLI")
    sub = parser.add_subparsers(dest="command_name", required=True)

    p = sub.add_parser("doctor", help="Check local harness prerequisites and screenshot permission")
    p.add_argument(
        "--skip-screen-check",
        action="store_true",
        help="Do not run the temporary 1×1 screencapture permission check",
    )
    p.set_defaults(func=doctor)

    p = sub.add_parser("start", help="Start one panel-backed managed Kitty terminal")
    add_start_config_args(p)
    p.add_argument("--restart", action="store_true", help="Stop any existing daemon state before starting")
    p.add_argument("--cwd", default=".", help="Working directory for the managed shell")
    p.add_argument("--shell", default=default_shell(), help="Shell/program to start in the managed terminal")
    p.add_argument("--cols", type=int, default=100, help="Managed terminal width in cells")
    p.add_argument("--rows", type=int, default=30, help="Managed terminal height in cells")
    p.add_argument("--visible", action="store_true", help="Place the panel visibly near the top-left for human inspection")
    p.add_argument("--json", action="store_true", help="Print machine-readable status after start")
    p.set_defaults(func=start_daemon)

    p = sub.add_parser("stop", help="Close managed panel/process")
    p.set_defaults(func=stop_daemon)

    p = sub.add_parser("status", help="Print daemon state")
    p.add_argument("--json", action="store_true", help="Print machine-readable status")
    p.set_defaults(func=status)

    p = sub.add_parser("send", help="Send text with {special} key tokens and {sleep:SECONDS} pauses")
    p.add_argument("--literal", action="store_true", help="Do not parse {special} key tokens")
    p.add_argument("script", nargs="+", help="Text/script to send, e.g. 'nvim file{enter}'")
    p.set_defaults(func=send)

    p = sub.add_parser("screenshot", help="Capture managed panel pixels to screen.png")
    add_output_arg(p, "screen.png")
    p.set_defaults(func=screenshot)

    p = sub.add_parser("get-text", help="Export managed terminal plain text to screen.txt")
    add_output_arg(p, "screen.txt")
    p.add_argument("--extent", default="screen", help="Kitty get-text extent")
    p.add_argument("--cursor", action="store_true", help="Append ANSI cursor position/style information")
    p.add_argument("--preserve-wraps", action="store_true", help="Preserve visual wraps with carriage return markers")
    p.set_defaults(func=get_text)

    p = sub.add_parser("get-ansi", help="Export managed terminal ANSI text to screen.ansi")
    add_output_arg(p, "screen.ansi")
    p.add_argument("--extent", default="screen", help="Kitty get-text extent")
    p.add_argument("--cursor", action="store_true", help="Append ANSI cursor position/style information")
    p.add_argument("--preserve-wraps", action="store_true", help="Preserve visual wraps with carriage return markers")
    p.set_defaults(func=get_ansi)

    p = sub.add_parser("debug-ls", help="Debug: print raw kitten @ ls JSON")
    add_output_arg(p, "kitty-ls.json")
    p.set_defaults(func=debug_ls)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
