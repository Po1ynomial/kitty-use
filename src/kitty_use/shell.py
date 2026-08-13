import math
import sys
import time
from pathlib import Path
from typing import Any

from kitty_use.errors import CliError
from kitty_use.kitty import current_context, kitty_to, load_kitty_tree, require_controller_state, tab_list, window_list
from kitty_use.values import plain_int_or_none

DEFAULT_SHELL_TIMEOUT = 30.0
DEFAULT_SHELL_INTERVAL = 0.1
KNOWN_SHELLS = {"bash", "dash", "fish", "ksh", "mksh", "sh", "tcsh", "zsh"}


def command_name(cmdline: Any) -> str | None:
    if not isinstance(cmdline, list) or not cmdline:
        return None
    first = cmdline[0]
    if not isinstance(first, str) or not first:
        return None
    return Path(first).name.lstrip("-") or first.lstrip("-") or first


def foreground_processes(window: dict[str, Any]) -> list[dict[str, Any]]:
    processes = window.get("foreground_processes")
    return [process for process in processes if isinstance(process, dict)] if isinstance(processes, list) else []


def foreground_commands(window: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for process in foreground_processes(window):
        name = command_name(process.get("cmdline"))
        if name:
            names.append(name)
    return names


def foreground_is_shell(window: dict[str, Any]) -> bool:
    names = foreground_commands(window)
    return bool(names) and all(name in KNOWN_SHELLS for name in names)


def find_window_context(tree: list[dict[str, Any]], window_id: int) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    for os_window in tree:
        for tab in tab_list(os_window):
            for window in window_list(tab):
                if window.get("id") == window_id:
                    return os_window, tab, window
    return None


def current_shell_window(socket: str) -> dict[str, Any]:
    context = current_context(load_kitty_tree(socket))
    if context is None:
        raise CliError("The controlled Kitty instance has no current window")
    return context[2]


def checked_shell_window(socket: str, *, force: bool) -> dict[str, Any]:
    window = current_shell_window(socket)
    in_alternate_screen = window.get("in_alternate_screen")
    if isinstance(in_alternate_screen, bool) and in_alternate_screen and not force:
        raise CliError(
            "Current Kitty window is in the alternate screen, which usually means a TUI is running. "
            "Use `kitty-use send` for TUI input, or rerun `kitty-use shell --force` if this is intentional."
        )

    if not foreground_is_shell(window) and not force:
        commands = foreground_commands(window)
        details = ", ".join(commands) if commands else "unknown foreground process"
        raise CliError(
            "Current Kitty window does not appear to be idle at a supported shell prompt. "
            f"Foreground: {details}. Use `kitty-use send` for non-shell input, or `--force` to bypass this check."
        )

    return window


def send_shell_command(socket: str, command: str) -> None:
    kitty_to(socket, ["send-text", command])
    kitty_to(socket, ["send-key", "enter"])


def command_status(window: dict[str, Any]) -> int | None:
    return plain_int_or_none(window.get("last_cmd_exit_status"))


def wait_for_shell_idle(
    socket: str,
    window_id: int,
    *,
    initial_status: int | None,
    initial_reported_cmdline: Any,
    use_prompt_state: bool,
    timeout: float,
    interval: float,
) -> int | None:
    if not math.isfinite(timeout) or timeout < 0:
        raise CliError("timeout must be a finite non-negative number")
    if not math.isfinite(interval) or interval <= 0:
        raise CliError("interval must be a finite positive number")

    deadline = time.monotonic() + timeout
    earliest_completion = time.monotonic() + min(0.2, timeout)
    saw_busy = False
    last_window: dict[str, Any] | None = None

    while True:
        tree = load_kitty_tree(socket)
        context = find_window_context(tree, window_id)
        if context is None:
            raise CliError(f"Kitty window {window_id} disappeared while waiting for shell command completion")
        window = context[2]
        last_window = window

        at_prompt = window.get("at_prompt")
        shell_foreground = foreground_is_shell(window)
        status = command_status(window)
        reported_cmdline = window.get("last_reported_cmdline")

        prompt_idle = isinstance(at_prompt, bool) and at_prompt and shell_foreground
        foreground_idle = shell_foreground
        if (use_prompt_state and isinstance(at_prompt, bool) and not at_prompt) or not shell_foreground:
            saw_busy = True

        status_changed = status is not None and status != initial_status
        reported_changed = reported_cmdline != initial_reported_cmdline
        grace_elapsed = time.monotonic() >= earliest_completion
        if use_prompt_state:
            if prompt_idle and (saw_busy or status_changed or reported_changed or grace_elapsed):
                return status
        elif foreground_idle and (saw_busy or status_changed or reported_changed or grace_elapsed):
            return status if status_changed or reported_changed else None

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            commands = foreground_commands(last_window) if last_window else []
            detail = f" Foreground: {', '.join(commands)}." if commands else ""
            raise CliError(
                "Timed out waiting for the shell to return to an idle prompt. "
                "If this command intentionally opens a persistent TUI, server, watcher, or REPL, "
                "rerun it with `kitty-use shell --no-wait ...`, then use `send`, `wait`, `screenshot`, "
                "and `get-text` to inspect or control it."
                f"{detail}"
            )
        time.sleep(min(interval, remaining))


def shell(args: Any) -> None:
    command = args.command
    if not command:
        return

    state = require_controller_state()
    socket = state["socket"]
    window = checked_shell_window(socket, force=args.force)
    raw_window_id = window.get("id")
    if not isinstance(raw_window_id, int) or isinstance(raw_window_id, bool):
        raise CliError("Current Kitty window does not have an integer id")
    window_id = raw_window_id

    at_prompt = window.get("at_prompt")
    use_prompt_state = isinstance(at_prompt, bool) and at_prompt
    if isinstance(at_prompt, bool) and not at_prompt and not args.force:
        print(
            "warning: Kitty does not report the current window at a shell prompt; "
            "using foreground-process idleness as a fallback, so exit status may be unknown",
            file=sys.stderr,
        )

    initial_status = command_status(window)
    initial_reported_cmdline = window.get("last_reported_cmdline")
    send_shell_command(socket, command)
    if args.no_wait:
        return

    status = wait_for_shell_idle(
        socket,
        window_id,
        initial_status=initial_status,
        initial_reported_cmdline=initial_reported_cmdline,
        use_prompt_state=use_prompt_state,
        timeout=args.timeout,
        interval=args.interval,
    )
    if status is None:
        print(
            "warning: shell returned idle, but Kitty did not report an exit status; "
            "shell integration may be unavailable",
            file=sys.stderr,
        )
        return
    if status != 0:
        raise SystemExit(status)
