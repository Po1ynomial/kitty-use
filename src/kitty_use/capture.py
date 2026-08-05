import os
import time
from pathlib import Path
from typing import Any

from kitty_use.constants import DEFAULT_START_TIMEOUT
from kitty_use.errors import CliError
from kitty_use.kitty import current_context, kitty_to, load_kitty_tree, require_controller_state
from kitty_use.snapshots import ensure_output_path
CAPTURE_POLL_INTERVAL = 0.05


def framebuffer_kitten_path() -> Path:
    return Path(__file__).with_name("_framebuffer_capture_kitten.py").resolve()


def temporary_capture_path(output: Path) -> Path:
    return output.with_name(f".{output.name}.kitty-use-{os.getpid()}-{time.time_ns()}.tmp")


def wait_for_capture(path: Path, *, timeout: float = DEFAULT_START_TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if path.exists() and path.stat().st_size > 0:
                return
        except OSError:
            pass
        if time.monotonic() >= deadline:
            raise CliError(
                "Timed out waiting for Kitty's framebuffer screenshot callback. "
                "Your Kitty version may not expose request_callback_with_thumbnail."
            )
        time.sleep(CAPTURE_POLL_INTERVAL)


def current_window_id(socket: str) -> int:
    context = current_context(load_kitty_tree(socket))
    if context is None:
        raise CliError(
            "Cannot find the current Kitty window id. "
            "Run `kitty-use status`; if the daemon looks stale, run `kitty-use start --restart`."
        )
    window_id = context[2].get("id")
    if not isinstance(window_id, int) or isinstance(window_id, bool):
        raise CliError("Current Kitty window does not have an integer id")
    return window_id


def ensure_png_output_path(value: str) -> Path:
    path = ensure_output_path(value).resolve()
    if path.suffix.lower() != ".png":
        raise CliError("screenshot currently writes PNG files; use an output path ending in .png")
    return path


def capture_framebuffer(socket: str, window_id: int, output: Path) -> None:
    tmp_path = temporary_capture_path(output)
    partial_path = Path(f"{tmp_path}.partial")
    try:
        kitty_to(
            socket,
            ["kitten", "--match", f"id:{window_id}", str(framebuffer_kitten_path()), str(tmp_path)],
        )
        wait_for_capture(tmp_path)
        tmp_path.replace(output)
    finally:
        for path in (tmp_path, partial_path):
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass


def screenshot(args: Any) -> None:
    output = ensure_png_output_path(args.output)
    state = require_controller_state()
    socket = state["socket"]
    window_id = current_window_id(socket)
    capture_framebuffer(socket, window_id, output)
    print(output)
