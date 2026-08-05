from argparse import ArgumentParser
import sys

from kitty_use.capture import screenshot
from kitty_use.doctor import doctor
from kitty_use.errors import CliError
from kitty_use.panel import default_shell, start_daemon, stop_daemon
from kitty_use.send_script import send
from kitty_use.shell import DEFAULT_SHELL_INTERVAL, DEFAULT_SHELL_TIMEOUT, shell
from kitty_use.snapshots import get_ansi, get_text
from kitty_use.status import status
from kitty_use.wait import DEFAULT_STABLE_SECONDS, DEFAULT_WAIT_INTERVAL, DEFAULT_WAIT_TIMEOUT, wait


def add_start_config_args(parser: ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--config", help="Optional kitty.conf to load; default is Kitty's normal user config search")
    group.add_argument("--isolated", action="store_true", help="Use --config NONE instead of Kitty's normal user config")


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="Drive and capture a controlled Kitty instance")
    sub = parser.add_subparsers(dest="command_name")

    p = sub.add_parser("doctor", help="Check tools, runtime state, and framebuffer capture backend")
    p.add_argument(
        "--skip-permission-check",
        action="store_true",
        help="No-op compatibility flag; screenshot capture no longer needs active macOS permission probes",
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
    p.add_argument("script", help="Text/script to send, e.g. 'vim file{enter}'")
    p.set_defaults(func=send)

    p = sub.add_parser("shell", help="Run a command at the current Kitty shell prompt")
    p.add_argument("command", help="Shell command to run, e.g. 'make test'")
    p.add_argument("--timeout", type=float, default=DEFAULT_SHELL_TIMEOUT, help="Maximum seconds to wait for the shell to become idle")
    p.add_argument("--interval", type=float, default=DEFAULT_SHELL_INTERVAL, help="Seconds between shell state observations")
    p.add_argument("--no-wait", action="store_true", help="Send the command and return without waiting for completion")
    p.add_argument("--force", action="store_true", help="Bypass shell prompt and alternate-screen safety checks")
    p.set_defaults(func=shell)

    p = sub.add_parser("wait", help="Wait for time, text, or visible-screen settling")
    wait_sub = p.add_subparsers(dest="wait_mode", required=True)
    p_wait = wait_sub.add_parser("seconds", help="Sleep for an exact number of seconds")
    p_wait.add_argument("seconds", type=float, help="Seconds to sleep")
    p_wait = wait_sub.add_parser("text", help="Wait until literal text appears on the visible screen")
    p_wait.add_argument("pattern", help="Literal text to wait for")
    p_wait.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT, help="Maximum seconds to wait")
    p_wait.add_argument("--interval", type=float, default=DEFAULT_WAIT_INTERVAL, help="Seconds between observations")
    p_wait = wait_sub.add_parser("gone", help="Wait until literal text disappears from the visible screen")
    p_wait.add_argument("pattern", help="Literal text to wait until absent")
    p_wait.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT, help="Maximum seconds to wait")
    p_wait.add_argument("--interval", type=float, default=DEFAULT_WAIT_INTERVAL, help="Seconds between observations")
    p_wait = wait_sub.add_parser("stable", help="Wait until visible text stops changing; this does not prove command completion")
    p_wait.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT, help="Maximum seconds to wait")
    p_wait.add_argument("--interval", type=float, default=DEFAULT_WAIT_INTERVAL, help="Seconds between observations")
    p_wait.add_argument("--stable-for", type=float, default=DEFAULT_STABLE_SECONDS, help="Seconds the visible text must stay unchanged")
    p.set_defaults(func=wait)

    p = sub.add_parser("screenshot", help="Capture current Kitty OS window framebuffer to a PNG file")
    p.add_argument("output", help="Output PNG path; must end in .png")
    p.set_defaults(func=screenshot)

    p = sub.add_parser("get-text", help="Export current Kitty window plain text to stdout or a file")
    p.add_argument("-o", "--output", help="Write to file instead of stdout")
    p.add_argument("--cursor", action="store_true", help="Append ANSI cursor position/style information")
    p.add_argument("--preserve-wraps", action="store_true", help="Preserve visual wraps with carriage return markers")
    p.set_defaults(func=get_text)

    p = sub.add_parser("get-ansi", help="Export current Kitty window ANSI text to stdout or a file")
    p.add_argument("-o", "--output", help="Write to file instead of stdout")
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
