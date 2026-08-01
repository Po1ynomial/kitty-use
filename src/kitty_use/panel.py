import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from kitty_use.constants import (
    DEFAULT_PANEL_SLIVER_PX,
    DEFAULT_PANEL_TOP,
    DEFAULT_PANEL_VERTICAL_OFFSET_GUESS,
    DEFAULT_START_TIMEOUT,
    DEFAULT_TARGET_TITLE,
    DEFAULT_VISIBLE_PANEL_LEFT,
    DEFAULT_WAIT_SECONDS,
)
from kitty_use.errors import CliError
from kitty_use.kitty import (
    controller_running,
    kitty_to,
    load_kitty_tree,
    normalize_socket,
    refresh_target_metadata,
    socket_file_from_address,
    wait_for_kitty,
)
from kitty_use.macos import main_display_bounds
from kitty_use.process import require_tool
from kitty_use.state import cleanup_runtime_files, load_state, runtime_dir, save_state, socket_path
from kitty_use.status import print_status


def default_shell() -> str:
    return os.environ.get("SHELL") or shutil.which("zsh") or shutil.which("bash") or "sh"


def bottom_right_panel_position(offset_x: int = 0, offset_y: int = DEFAULT_PANEL_VERTICAL_OFFSET_GUESS) -> tuple[int, int]:
    display_x, display_y, display_width, display_height = main_display_bounds()
    return (
        display_x + display_width - DEFAULT_PANEL_SLIVER_PX - offset_x,
        display_y + display_height - DEFAULT_PANEL_SLIVER_PX - offset_y,
    )


def default_panel_position(*, visible: bool) -> tuple[int, int]:
    if visible:
        return (DEFAULT_VISIBLE_PANEL_LEFT, DEFAULT_PANEL_TOP)
    return bottom_right_panel_position()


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


def prepare_socket() -> str:
    runtime_dir().mkdir(parents=True, exist_ok=True)
    socket = normalize_socket(str(socket_path()))
    existing = kitty_to(socket, ["ls"], check=False)
    if existing.returncode == 0:
        raise CliError("A kitty-use daemon is already responding. Run `kitty-use stop` or `kitty-use start --restart`.")

    socket_file = socket_file_from_address(socket)
    if socket_file is not None and socket_file.exists():
        socket_file.unlink()
    return socket


def config_mode(args: Any) -> str:
    return "explicit" if args.config else "isolated" if args.isolated else "user"


def add_config_args(command: list[str], args: Any) -> None:
    if args.config:
        command.extend(["--config", args.config])
    elif args.isolated:
        command.extend(["--config", "NONE"])


def start_panel_terminal(args: Any) -> dict[str, Any]:
    require_tool("kitten")

    socket = prepare_socket()
    log_path = runtime_dir() / "kitty-panel.log"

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
    add_config_args(command, args)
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
        "config_mode": config_mode(args),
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


def start_window_terminal(args: Any) -> dict[str, Any]:
    require_tool("kitty")
    require_tool("kitten")

    socket = prepare_socket()
    log_path = runtime_dir() / "kitty-controller.log"
    command = [
        "kitty",
        "--start-as=hidden",
        f"--listen-on={socket}",
        "-o",
        "allow_remote_control=socket-only",
        "-o",
        "macos_hide_from_tasks=yes",
        "-o",
        "macos_quit_when_last_window_closed=yes",
    ]
    add_config_args(command, args)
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
    controller_window_id = find_initial_target_window(socket)
    launch = kitty_to(
        socket,
        [
            "launch",
            "--type=os-window",
            "--cwd",
            str(Path(args.cwd).resolve()),
            "--title",
            DEFAULT_TARGET_TITLE,
            "--os-window-title",
            DEFAULT_TARGET_TITLE,
            args.shell,
        ],
    )
    try:
        target_window_id = int(launch.stdout.strip())
    except ValueError as exc:
        raise CliError(f"Kitty did not report a target window id after launch: {launch.stdout!r}") from exc

    kitty_to(
        socket,
        [
            "resize-os-window",
            "--match",
            f"id:{target_window_id}",
            "--unit=cells",
            "--width",
            str(args.cols),
            "--height",
            str(args.rows),
        ],
        check=False,
    )
    state: dict[str, Any] = {
        "pid": process.pid,
        "socket": socket,
        "runtime_dir": str(runtime_dir()),
        "log_path": str(log_path),
        "started_at": time.time(),
        "backend": "window",
        "config_mode": config_mode(args),
        "config": args.config,
        "controller_window_id": controller_window_id,
        "target_window_id": target_window_id,
        "target_cwd": str(Path(args.cwd).resolve()),
        "target_shell": args.shell,
        "cols": args.cols,
        "rows": args.rows,
        "visible_mode": True,
        "os_window_title": DEFAULT_TARGET_TITLE,
    }
    time.sleep(DEFAULT_WAIT_SECONDS)
    return refresh_target_metadata(state, timeout=DEFAULT_START_TIMEOUT)


def start_daemon(args: Any) -> None:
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

    state = start_window_terminal(args) if args.visible else start_panel_terminal(args)
    save_state(state)
    print_status("kitty-use started", state, running=True, as_json=args.json)


def stop_daemon(_args: Any, *, quiet: bool = False) -> None:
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
