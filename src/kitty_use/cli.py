import argparse
import sys
from typing import Any

from kitty_use.capture import screenshot
from kitty_use.doctor import doctor
from kitty_use.errors import CliError
from kitty_use.panel import default_shell, start_daemon, stop_daemon
from kitty_use.send_script import send
from kitty_use.snapshots import get_ansi, get_text
from kitty_use.status import status


def add_start_config_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--config", help="Optional kitty.conf to load; default is Kitty's normal user config search")
    group.add_argument("--isolated", action="store_true", help="Use --config NONE instead of Kitty's normal user config")


def add_output_arg(parser: argparse.ArgumentParser, default_name: str, *, default_stdout: bool = False) -> None:
    if default_stdout:
        parser.add_argument("-o", "--output", help=f"Write to file instead of stdout; suggested extension from ./{default_name}")
    else:
        parser.add_argument("-o", "--output", help=f"Output file; defaults to ./{default_name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Drive and capture a controlled Kitty instance")
    sub = parser.add_subparsers(dest="command_name")

    p = sub.add_parser("doctor", help="Check local harness prerequisites and macOS permissions")
    p.add_argument(
        "--skip-permission-check",
        action="store_true",
        help="Do not run active macOS permission checks that may trigger prompts",
    )
    p.set_defaults(func=doctor)

    p = sub.add_parser("start", help="Start one controlled Kitty instance")
    add_start_config_args(p)
    p.add_argument("--restart", action="store_true", help="Stop any existing daemon state before starting")
    p.add_argument("--cwd", default=".", help="Working directory for the managed shell")
    p.add_argument("--shell", default=default_shell(), help="Shell/program to start in the managed terminal")
    p.add_argument("--cols", type=int, default=100, help="Initial window width in cells")
    p.add_argument("--rows", type=int, default=30, help="Initial window height in cells")
    p.add_argument("--visible", action="store_true", help="Use a normal draggable Kitty window for human inspection")
    p.add_argument("--json", action="store_true", help="Print machine-readable status after start")
    p.set_defaults(func=start_daemon)

    p = sub.add_parser("stop", help="Close controlled Kitty instance")
    p.set_defaults(func=stop_daemon)

    p = sub.add_parser("status", help="Print daemon state")
    p.add_argument("--json", action="store_true", help="Print machine-readable status")
    p.add_argument("--verbose", action="store_true", help="Include sanitized Kitty OS window/tab/window details")
    p.set_defaults(func=status)

    p = sub.add_parser("send", help="Send text to Kitty's current active window with {special} key tokens")
    p.add_argument("--literal", action="store_true", help="Do not parse {special} key tokens")
    p.add_argument("script", nargs="+", help="Text/script to send, e.g. 'vim file{enter}'")
    p.set_defaults(func=send)

    p = sub.add_parser("screenshot", help="Capture current Kitty OS window pixels to screen.png")
    add_output_arg(p, "screen.png")
    p.set_defaults(func=screenshot)

    p = sub.add_parser("get-text", help="Export current Kitty window plain text to stdout or a file")
    add_output_arg(p, "screen.txt", default_stdout=True)
    p.add_argument("--cursor", action="store_true", help="Append ANSI cursor position/style information")
    p.add_argument("--preserve-wraps", action="store_true", help="Preserve visual wraps with carriage return markers")
    p.set_defaults(func=get_text)

    p = sub.add_parser("get-ansi", help="Export current Kitty window ANSI text to stdout or a file")
    add_output_arg(p, "screen.ansi", default_stdout=True)
    p.add_argument("--cursor", action="store_true", help="Append ANSI cursor position/style information")
    p.add_argument("--preserve-wraps", action="store_true", help="Preserve visual wraps with carriage return markers")
    p.set_defaults(func=get_ansi)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if not hasattr(args, "func"):
        parser.print_help()
        return
    try:
        args.func(args)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
