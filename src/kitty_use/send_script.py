import math
import time
from typing import Any, Literal

from kitty_use.constants import DEFAULT_SEND_SEGMENT_DELAY
from kitty_use.errors import CliError
from kitty_use.kitty import kitty_to, require_daemon_state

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


def send(args: Any) -> None:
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
