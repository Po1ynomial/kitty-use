import json
import platform
import shutil
import sys
from typing import Any, Literal

from kitty_use.constants import EXPECTED_RUNTIME_FILES, STATE_SCHEMA_VERSION
from kitty_use.errors import CliError
from kitty_use.kitty import controller_running, refresh_current_metadata
from kitty_use.macos import accessibility_probe, main_display_bounds
from kitty_use.process import run_command, short_command_output
from kitty_use.state import runtime_dir, state_path, validate_state_schema


def tool_version(tool: str, path: str) -> str | None:
    if tool in {"kitty", "kitten"}:
        return short_command_output([path, "--version"])
    return None


def doctor(args: Any) -> None:
    errors = 0
    warnings = 0

    def emit(
        status: Literal["ok", "warn", "error", "info"],
        label: str,
        value: str,
        details: list[str] | None = None,
    ) -> None:
        nonlocal errors, warnings
        symbols = {"ok": "✓", "warn": "!", "error": "✗", "info": "i"}
        if status == "error":
            errors += 1
        elif status == "warn":
            warnings += 1
        print(f"  {symbols[status]} {label:<15} {value}")
        for detail in details or []:
            print(f"    {'':<15} {detail}")

    def section(title: str) -> None:
        print()
        print(title)

    print("kitty-use doctor")

    section("System")
    emit("ok", "platform", platform.platform())
    emit("ok", "python", platform.python_version())

    section("Tools")
    tool_paths: dict[str, str | None] = {}
    tool_names = ["kitty", "kitten", "screencapture"]
    if platform.system() == "Darwin":
        tool_names.append("osascript")
    for name in tool_names:
        path = shutil.which(name)
        tool_paths[name] = path
        if path:
            version = tool_version(name, path)
            value = path if not version else f"{path} ({version})"
            emit("ok", name, value)
        else:
            emit("error", name, "not found on PATH")

    section("Runtime state")
    runtime = runtime_dir()
    try:
        runtime.mkdir(parents=True, exist_ok=True)
        probe = runtime / ".doctor-write-test"
        probe.write_text("ok")
        probe.unlink()
        emit("ok", "runtime dir", str(runtime))
        emit("ok", "writable", "yes")
    except OSError as exc:
        emit("error", "runtime dir", str(runtime), [str(exc)])

    state: dict[str, Any] | None = None
    state_file = state_path()
    try:
        entries = sorted(path.name for path in runtime.iterdir()) if runtime.exists() else []
    except OSError as exc:
        entries = []
        emit("error", "contents", "cannot list runtime directory", [str(exc)])

    unknown = [name for name in entries if name not in EXPECTED_RUNTIME_FILES]
    if unknown:
        emit("error", "contents", "not clean", [f"unknown file: {name}" for name in unknown])
    elif state_file.exists():
        try:
            loaded = json.loads(state_file.read_text())
            state = validate_state_schema(loaded, state_file)
            extra = [name for name in entries if name != "state.json"]
            detail = "recognized runtime files present" if extra else "only state.json present"
            emit("ok", "state schema", f"valid schema_version={STATE_SCHEMA_VERSION}", [detail])
        except (OSError, json.JSONDecodeError, CliError) as exc:
            emit("error", "state schema", "invalid", [str(exc)])
    elif entries:
        emit("error", "contents", "stale files without state.json", entries)
    else:
        emit("ok", "contents", "empty")

    if state:
        if controller_running(state):
            refreshed = refresh_current_metadata(dict(state))
            platform_window_id = refreshed.get("platform_window_id")
            current_os_window_id = refreshed.get("current_os_window_id")
            current_tab_id = refreshed.get("current_tab_id")
            current_window_id = refreshed.get("current_window_id")
            emit("ok", "daemon", "running")
            if isinstance(current_window_id, int):
                value = f"os window {current_os_window_id}, tab {current_tab_id}, window {current_window_id}"
                if isinstance(platform_window_id, int):
                    value += f", platform window id {platform_window_id}"
                emit("ok", "current", value)
        else:
            emit("warn", "daemon", "not running", ["state.json exists but the saved Kitty socket is not responding"])
    else:
        emit("info", "daemon", "not running")

    if args.skip_permission_check:
        section("Permissions")
        emit("info", "permissions", "skipped by --skip-permission-check")
    else:
        section("Screenshot permission")
        if platform.system() != "Darwin":
            emit("error", "backend", "unsupported", ["screenshots currently require macOS screencapture"])
        elif not tool_paths.get("screencapture"):
            emit("error", "screencapture", "not found on PATH")
        else:
            emit(
                "info",
                "checking",
                "capturing a temporary 1×1 pixel",
                ["macOS may ask for Screen Recording permission"],
            )
            display_x, display_y, _, _ = main_display_bounds()
            test_path = runtime / "doctor-screencapture.png"
            result = run_command(
                ["screencapture", "-x", "-R", f"{display_x},{display_y},1,1", str(test_path)],
                check=False,
            )
            try:
                if result.returncode == 0 and test_path.exists() and test_path.stat().st_size > 0:
                    emit("ok", "screencapture", "permission works")
                else:
                    details = [line for line in [result.stderr.strip(), result.stdout.strip()] if line]
                    if not details:
                        details = ["no image was written"]
                    emit(
                        "error",
                        "screencapture",
                        "capture failed",
                        [
                            *details,
                            "Grant Screen Recording permission to your terminal/app, then rerun doctor.",
                        ],
                    )
            finally:
                try:
                    if test_path.exists():
                        test_path.unlink()
                except OSError:
                    pass

        section("Accessibility permission")
        if platform.system() != "Darwin":
            emit("info", "accessibility", "not required on this platform")
        elif not tool_paths.get("osascript"):
            emit("warn", "osascript", "not found on PATH", ["covered visible-window screenshots cannot be raised without focus"])
        else:
            emit(
                "info",
                "checking",
                "querying System Events",
                ["macOS may ask for Accessibility permission"],
            )
            result = accessibility_probe()
            if result.returncode == 0:
                emit("ok", "accessibility", "permission works")
            else:
                details = [line for line in [result.stderr.strip(), result.stdout.strip()] if line]
                if not details:
                    details = ["System Events query failed"]
                emit(
                    "warn",
                    "accessibility",
                    "permission not verified",
                    [
                        *details,
                        "Grant Accessibility permission to your terminal/app for covered --visible screenshots.",
                    ],
                )

    print()
    if errors:
        print(f"Result: FAIL ({errors} error{'s' if errors != 1 else ''}, {warnings} warning{'s' if warnings != 1 else ''})")
        sys.stdout.flush()
        raise CliError("doctor found blocking problems")
    if warnings:
        print(f"Result: OK with {warnings} warning{'s' if warnings != 1 else ''}")
    else:
        print("Result: OK")
