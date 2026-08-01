import platform
import time
from typing import Any

from kitty_use.constants import DEFAULT_SCREENSHOT_SHOW_DELAY, DEFAULT_START_TIMEOUT
from kitty_use.errors import CliError
from kitty_use.kitty import refresh_target_metadata, require_daemon_state
from kitty_use.macos import window_bounds
from kitty_use.panel import bottom_right_panel_position, move_panel, set_panel_visibility
from kitty_use.process import require_tool, run_command
from kitty_use.snapshots import output_file
from kitty_use.state import save_state


def screenshot(args: Any) -> None:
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
