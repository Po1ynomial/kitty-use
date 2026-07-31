import argparse
import ctypes
import json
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
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path("/tmp") / f"{APP_NAME}-{os.getuid()}"


def state_path() -> Path:
    return runtime_dir() / "state.json"


def socket_path() -> Path:
    return runtime_dir() / "kitty.sock"


def load_state() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError(f"Cannot read harness state from {path}: {exc}") from exc


def save_state(state: dict[str, Any]) -> None:
    runtime_dir().mkdir(parents=True, exist_ok=True)
    state_path().write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def remove_state() -> None:
    path = state_path()
    if path.exists():
        path.unlink()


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

    log_file = log_path.open("ab")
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
    state = load_state()

    if args.restart and controller_running(state):
        stop_daemon(args, quiet=True)
        state = {}

    if controller_running(state):
        state = refresh_target_metadata(state)
        if state.get("target_exists"):
            save_state(state)
            print(json.dumps(public_status(state), indent=2, sort_keys=True))
            return
        stop_daemon(args, quiet=True)

    state = start_panel_terminal(args)
    save_state(state)
    print(json.dumps(public_status(state), indent=2, sort_keys=True))


def stop_daemon(_args: argparse.Namespace, *, quiet: bool = False) -> None:
    state = load_state()
    socket = state.get("socket") or normalize_socket(str(socket_path()))

    if isinstance(socket, str):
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
            raise CliError(f"Cannot terminate saved kitty PID {pid}: {exc}") from exc

    remove_state()
    if not quiet:
        print(f"stopped {socket}")


def public_status(state: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "backend",
        "socket",
        "pid",
        "target_exists",
        "target_window_id",
        "platform_window_id",
        "target_cwd",
        "target_shell",
        "target_columns",
        "target_lines",
        "cols",
        "rows",
        "config_mode",
        "config",
        "visible_mode",
        "panel_visible",
        "offset_x",
        "offset_y",
    ]
    return {key: state.get(key) for key in keys if key in state}


def status(_args: argparse.Namespace) -> None:
    state = load_state()
    if controller_running(state):
        state = refresh_target_metadata(state)
        save_state(state)
    else:
        state = {**state, "target_exists": False}
    print(json.dumps(public_status(state), indent=2, sort_keys=True))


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
                segments.append(("sleep", token.split(":", 1)[1]))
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
            try:
                seconds = float(value)
            except ValueError as exc:
                raise CliError(f"Invalid sleep duration: {value!r}") from exc
            time.sleep(seconds)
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
        raise CliError("Cannot find platform_window_id for managed Kitty panel")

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
        raise CliError("Cannot find platform_window_id for managed Kitty panel")

    path = output_file(args.output, "screen.png")
    try:
        run_command(["screencapture", "-x", "-l", str(platform_window_id), str(path)])
    except CliError as exc:
        raise CliError(
            "screencapture failed. On macOS this usually means Screen Recording permission is missing, "
            "the session has no capturable display, or the Kitty panel is not live-rendered. "
            f"Tried platform_window_id={platform_window_id}."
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


def doctor(_args: argparse.Namespace) -> None:
    rows = []
    for name in ["kitty", "kitten", "screencapture"]:
        rows.append({"tool": name, "path": shutil.which(name), "required": name != "screencapture"})
    print(json.dumps({"platform": platform.platform(), "tools": rows}, indent=2))
    missing = [row["tool"] for row in rows if row["required"] and not row["path"]]
    if missing:
        raise CliError(f"Missing required tools: {', '.join(missing)}")


def add_start_config_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--config", help="Optional kitty.conf to load; default is Kitty's normal user config search")
    group.add_argument("--isolated", action="store_true", help="Use --config NONE instead of Kitty's normal user config")


def add_output_arg(parser: argparse.ArgumentParser, default_name: str) -> None:
    parser.add_argument("-o", "--output", help=f"Output file; defaults to ./{default_name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Daemon-first Kitty real-render harness CLI")
    sub = parser.add_subparsers(dest="command_name", required=True)

    p = sub.add_parser("doctor", help="Check local harness prerequisites")
    p.set_defaults(func=doctor)

    p = sub.add_parser("start", help="Start one panel-backed managed Kitty terminal")
    add_start_config_args(p)
    p.add_argument("--restart", action="store_true", help="Stop any existing daemon state before starting")
    p.add_argument("--cwd", default=".", help="Working directory for the managed shell")
    p.add_argument("--shell", default=default_shell(), help="Shell/program to start in the managed terminal")
    p.add_argument("--cols", type=int, default=100, help="Managed terminal width in cells")
    p.add_argument("--rows", type=int, default=30, help="Managed terminal height in cells")
    p.add_argument("--visible", action="store_true", help="Place the panel visibly near the top-left for human inspection")
    p.set_defaults(func=start_daemon)

    p = sub.add_parser("stop", help="Close managed panel/process")
    p.set_defaults(func=stop_daemon)

    p = sub.add_parser("status", help="Print daemon state")
    p.set_defaults(func=status)

    p = sub.add_parser("send", help="Send text with {special} key tokens to the managed terminal")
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
