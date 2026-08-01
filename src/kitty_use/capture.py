import platform
import time
from typing import Any

from kitty_use.constants import DEFAULT_SCREENSHOT_SHOW_DELAY, DEFAULT_START_TIMEOUT, DEFAULT_VISIBLE_SCREENSHOT_RAISE_DELAY
from kitty_use.errors import CliError
from kitty_use.kitty import refresh_current_metadata, require_controller_state
from kitty_use.macos import axraise_window, window_bounds, window_partly_visible
from kitty_use.panel import bottom_right_panel_position, move_panel, set_panel_visibility
from kitty_use.process import require_tool, run_command
from kitty_use.snapshots import output_file
from kitty_use.state import save_state


def require_platform_window_id(state: dict[str, Any]) -> int:
    platform_window_id = state.get("platform_window_id")
    if not isinstance(platform_window_id, int):
        raise CliError(
            "Cannot find the macOS window id for the current Kitty OS window. "
            "Run `kitty-use status`; if the daemon looks stale, run `kitty-use start --restart`."
        )
    return platform_window_id


def capture_platform_window(platform_window_id: int, output: str | None) -> None:
    path = output_file(output, "screen.png")
    try:
        run_command(["screencapture", "-x", "-l", str(platform_window_id), str(path)])
    except CliError as exc:
        raise CliError(
            "screencapture failed. Run `kitty-use doctor` to verify Screen Recording permission. "
            "If permission was just granted, restart your terminal/app and try again. "
            "If doctor passes, run `kitty-use start --restart` to recreate the instance."
        ) from exc
    print(path)


def screenshot_panel(args: Any, state: dict[str, Any]) -> None:
    platform_window_id = require_platform_window_id(state)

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
    state = refresh_current_metadata(state, timeout=DEFAULT_START_TIMEOUT)
    save_state(state)

    platform_window_id = require_platform_window_id(state)
    try:
        capture_platform_window(platform_window_id, args.output)
    finally:
        state = set_panel_visibility(state, visible=False)
        save_state(state)


def screenshot_visible_window(args: Any, state: dict[str, Any]) -> None:
    platform_window_id = require_platform_window_id(state)
    if not window_partly_visible(platform_window_id):
        title = state.get("os_window_title") or state.get("current_window_title")
        if not isinstance(title, str) or not title:
            raise CliError("Cannot raise the current Kitty OS window because its title is unknown. Run `kitty-use start --restart --visible`.")
        axraise_window(title)
        state["last_axraised_at"] = time.time()
        time.sleep(DEFAULT_VISIBLE_SCREENSHOT_RAISE_DELAY)
    else:
        time.sleep(DEFAULT_SCREENSHOT_SHOW_DELAY)
    state = refresh_current_metadata(state, timeout=DEFAULT_START_TIMEOUT)
    state["last_visible_capture_at"] = time.time()
    save_state(state)
    capture_platform_window(require_platform_window_id(state), args.output)


def screenshot(args: Any) -> None:
    if platform.system() != "Darwin":
        raise CliError("Prototype screenshot backend currently supports macOS screencapture only")
    require_tool("screencapture")

    state = refresh_current_metadata(require_controller_state(), timeout=DEFAULT_START_TIMEOUT)
    if state.get("backend") == "window":
        screenshot_visible_window(args, state)
    else:
        screenshot_panel(args, state)
