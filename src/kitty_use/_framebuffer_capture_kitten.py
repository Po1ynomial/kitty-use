"""Custom no-UI kitten used by kitty-use for framebuffer screenshots.

This file is executed inside Kitty's main process via ``kitten @ kitten``.
It uses Kitty's internal thumbnail callback to read rendered RGBA pixels from
Kitty's framebuffer after rendering and before buffer swap.
"""

import os
import sys

CALLBACK_NAME = "__ku_fb_capture"
MAX_CAPTURE_WIDTH = 16384


def kitty_result_handler(**kwargs):
    try:
        module = __import__("kittens.tui.handler", fromlist=["result_handler"])
    except ImportError as exc:
        raise RuntimeError("Kitty result_handler API is unavailable") from exc
    return module.result_handler(**kwargs)


def main(_args: list[str]) -> None:
    print(
        "This helper must be run inside a controlled Kitty instance via remote control.",
        file=sys.stderr,
    )
    raise SystemExit(1)


@kitty_result_handler(no_ui=True)
def handle_result(args: list[str], _data: str | None, target_window_id: int, boss) -> None:
    try:
        fast_data_types = __import__(
            "kitty.fast_data_types",
            fromlist=[
                "current_focused_os_window_id",
                "png_from_32bit_rgba_data",
                "request_callback_with_thumbnail",
            ],
        )
    except ImportError as exc:
        raise RuntimeError("Kitty framebuffer thumbnail API is unavailable") from exc

    if len(args) < 2:
        raise ValueError("missing output path")

    output_path = os.path.abspath(os.path.expanduser(args[1]))
    target_window = boss.window_id_map.get(target_window_id)
    os_window_id = target_window.os_window_id if target_window else fast_data_types.current_focused_os_window_id()

    import types

    background = background_color(target_window)
    setattr(
        boss,
        CALLBACK_NAME,
        types.MethodType(_make_callback(output_path, fast_data_types.png_from_32bit_rgba_data, background), boss),
    )
    fast_data_types.request_callback_with_thumbnail(
        CALLBACK_NAME,
        os_window_id,
        0,  # full OS window, including tab bar when present
        True,
        1.0,  # native framebuffer resolution
        MAX_CAPTURE_WIDTH,
    )


def _make_callback(output_path: str, png_from_32bit_rgba_data, background: tuple[int, int, int]):
    def save_pixels(_self, _os_window_id: int, _window_id: int, pixels: bytes, width: int, height: int) -> None:
        partial_path = f"{output_path}.partial"
        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            png = png_from_32bit_rgba_data(flatten_rgba(bytes(pixels), background), width, height, False)
            with open(partial_path, "wb") as file:
                file.write(png)
            os.replace(partial_path, output_path)
        except OSError as exc:
            raise RuntimeError(f"Cannot write framebuffer capture to {output_path}: {exc}") from exc

    return save_pixels


def background_color(window) -> tuple[int, int, int]:
    try:
        color = window.screen.color_profile.default_bg if window else None
        if color is not None:
            value = int(color)
            return (value >> 16) & 255, (value >> 8) & 255, value & 255
    except Exception:
        pass
    return 0, 0, 0


def flatten_rgba(rgba: bytes, background: tuple[int, int, int]) -> bytes:
    br, bg, bb = background
    flattened = bytearray(rgba)
    for offset in range(0, len(flattened), 4):
        alpha = flattened[offset + 3]
        if alpha == 255:
            continue
        if alpha == 0:
            flattened[offset] = br
            flattened[offset + 1] = bg
            flattened[offset + 2] = bb
        else:
            inverse = 255 - alpha
            flattened[offset] = (flattened[offset] * alpha + br * inverse + 127) // 255
            flattened[offset + 1] = (flattened[offset + 1] * alpha + bg * inverse + 127) // 255
            flattened[offset + 2] = (flattened[offset + 2] * alpha + bb * inverse + 127) // 255
        flattened[offset + 3] = 255
    return bytes(flattened)
