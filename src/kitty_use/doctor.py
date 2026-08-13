import json
import platform
import shutil
import sys
from typing import Any, Literal

from kitty_use.constants import EXPECTED_RUNTIME_FILES, STATE_SCHEMA_VERSION
from kitty_use.doctor_capture import run_capture_check
from kitty_use.errors import CliError
from kitty_use.kitty import controller_running, current_context, load_kitty_tree
from kitty_use.process import short_command_output
from kitty_use.state import migrate_legacy_state, runtime_dir, state_path, validate_state_schema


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
    for name in ["kitty", "kitten"]:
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
            raw_state = json.loads(state_file.read_text())
            loaded = migrate_legacy_state(raw_state)
            state = validate_state_schema(loaded, state_file)
            extra = [name for name in entries if name != "state.json"]
            detail = "recognized runtime files present" if extra else "only state.json present"
            raw_version = raw_state.get("schema_version") if isinstance(raw_state, dict) else None
            schema_value = (
                f"compatible legacy schema_version={raw_version}"
                if raw_version != STATE_SCHEMA_VERSION
                else f"valid schema_version={STATE_SCHEMA_VERSION}"
            )
            emit("ok", "state schema", schema_value, [detail])
        except (OSError, json.JSONDecodeError, CliError) as exc:
            emit("error", "state schema", "invalid", [str(exc)])
    elif entries:
        emit("error", "contents", "stale files without state.json", entries)
    else:
        emit("ok", "contents", "empty")

    if state:
        if not tool_paths.get("kitten"):
            emit("warn", "daemon", "not checked", ["kitten is not available for the reachability check"])
        elif controller_running(state):
            emit("ok", "daemon", "running")
            socket = state.get("socket")
            if isinstance(socket, str):
                context = current_context(load_kitty_tree(socket))
                if context:
                    os_window, tab, window = context
                    current_os_window_id = os_window.get("id")
                    platform_window_id = os_window.get("platform_window_id")
                    current_tab_id = tab.get("id")
                    current_window_id = window.get("id")
                    value = f"os window {current_os_window_id}, tab {current_tab_id}, window {current_window_id}"
                    if isinstance(platform_window_id, int):
                        value += f", platform window id {platform_window_id}"
                    emit("ok", "current", value)
                else:
                    emit("warn", "current", "no current Kitty window reported")
        else:
            emit("warn", "daemon", "not running", ["state.json exists but the saved Kitty socket is not responding"])
    else:
        emit("info", "daemon", "not running")

    section("Screenshot support")
    if args.capture:
        kitten_path = tool_paths.get("kitten")
        if not kitten_path:
            emit("error", "capture", "not run", ["kitten is not available"])
        else:
            try:
                result = run_capture_check(kitten_path)
                counts = ", ".join(str(count) for count in result.signal_counts)
                emit(
                    "ok",
                    "capture",
                    f"passed ({result.width}×{result.height})",
                    [f"rendered probe signal pixels: {counts}"],
                )
            except (CliError, OSError) as exc:
                emit("error", "capture", "failed", [str(exc)])
    else:
        emit(
            "info",
            "backend",
            "Kitty framebuffer PNG (not actively tested)",
            ["rerun with --capture for an isolated end-to-end framebuffer check"],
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
