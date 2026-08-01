from pathlib import Path
from typing import Any

from kitty_use.kitty import kitty_to, require_daemon_state


def output_file(value: str | None, default_name: str) -> Path:
    path = Path(value or default_name).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_text_snapshot(args: Any, *, ansi: bool) -> None:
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


def get_text(args: Any) -> None:
    write_text_snapshot(args, ansi=False)


def get_ansi(args: Any) -> None:
    write_text_snapshot(args, ansi=True)
