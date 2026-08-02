import math
import time
from typing import Any

from kitty_use.errors import CliError
from kitty_use.kitty import kitty_to, require_controller_state

DEFAULT_WAIT_TIMEOUT = 10.0
DEFAULT_WAIT_INTERVAL = 0.2
DEFAULT_STABLE_SECONDS = 0.6


def finite_non_negative(value: float, label: str) -> float:
    if not math.isfinite(value) or value < 0:
        raise CliError(f"{label} must be a finite non-negative number")
    return value


def finite_positive(value: float, label: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise CliError(f"{label} must be a finite positive number")
    return value


def current_screen_text(socket: str) -> str:
    return kitty_to(socket, ["get-text", "--extent", "screen"]).stdout


def wait_seconds(seconds: float) -> None:
    time.sleep(finite_non_negative(seconds, "seconds"))


def wait_text(socket: str, pattern: str, *, timeout: float, interval: float, present: bool) -> None:
    deadline = time.monotonic() + finite_non_negative(timeout, "timeout")
    interval = finite_positive(interval, "interval")
    while True:
        text = current_screen_text(socket)
        found = pattern in text
        if found is present:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            condition = "appear" if present else "disappear"
            raise CliError(f"Timed out waiting for text to {condition}: {pattern!r}")
        time.sleep(min(interval, remaining))


def wait_stable(socket: str, *, timeout: float, interval: float, stable_for: float) -> None:
    deadline = time.monotonic() + finite_non_negative(timeout, "timeout")
    interval = finite_positive(interval, "interval")
    stable_for = finite_non_negative(stable_for, "stable-for")
    previous: str | None = None
    stable_since: float | None = None

    while True:
        now = time.monotonic()
        text = current_screen_text(socket)
        if text == previous:
            if stable_since is not None and now - stable_since >= stable_for:
                return
        else:
            previous = text
            stable_since = now

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CliError(
                f"Timed out waiting for the visible screen to stay unchanged for {stable_for:g}s. "
                "Screen stability is only a settling heuristic; it does not prove a silent command has completed."
            )
        time.sleep(min(interval, remaining))


def wait(args: Any) -> None:
    if args.wait_mode == "seconds":
        wait_seconds(args.seconds)
        return

    state = require_controller_state()
    socket = state["socket"]
    timeout = args.timeout
    interval = args.interval

    if args.wait_mode == "text":
        wait_text(socket, args.pattern, timeout=timeout, interval=interval, present=True)
    elif args.wait_mode == "gone":
        wait_text(socket, args.pattern, timeout=timeout, interval=interval, present=False)
    elif args.wait_mode == "stable":
        wait_stable(socket, timeout=timeout, interval=interval, stable_for=args.stable_for)
    else:
        raise CliError(f"Unknown wait mode: {args.wait_mode}")
