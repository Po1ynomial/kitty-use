# Map

## Current Shape

- `src/kitty_use/cli.py` — argparse parser and command dispatch; package script entrypoint calls `main`.
- `src/kitty_use/panel.py` — Kitty lifecycle: hidden panel backend, visible window backend, start, stop, move, visibility, default shell/position.
- `src/kitty_use/kitty.py` — `kitten @` remote-control helpers, active OS window/tab/window resolution, and current metadata refresh.
- `src/kitty_use/state.py` — XDG runtime paths, state schema validation, load/save/cleanup.
- `src/kitty_use/capture.py` — screenshot command flow.
- `src/kitty_use/macos.py` — CoreGraphics display/window bounds and visibility helpers, plus Accessibility `AXRaise`.
- `src/kitty_use/send_script.py` — `{key}` and `{sleep:SECONDS}` parsing plus send command.
- `src/kitty_use/shell.py` — shell command runner using Kitty foreground process, prompt, and exit-status state.
- `src/kitty_use/snapshots.py` — get-text/get-ansi snapshot commands and output path helper.
- `src/kitty_use/wait.py` — wait command modes for seconds, visible text appearance/disappearance, and screen settling.
- `src/kitty_use/status.py` — human-readable/JSON status formatting, including sanitized Kitty instance hierarchy for `--verbose`.
- `src/kitty_use/doctor.py` — prerequisite, runtime, and screenshot permission checks.
- `src/kitty_use/__init__.py` and `src/kitty_use/__main__.py` — thin entrypoints.

## Current Behavior

- `kitty-use start` creates one hidden Kitty panel daemon using user config by default or `--isolated`.
- `kitty-use start --visible` creates a hidden Kitty controller and a normal draggable Kitty OS window.
- `kitty-use send` sends text, key tokens, and `{sleep:SECONDS}` pauses to Kitty's current active window in the controlled instance.
- `kitty-use shell COMMAND` runs a command at the current Kitty shell prompt, refuses likely TUI/non-shell states by default, and waits for Kitty to report the shell idle again; use `--no-wait` for persistent TUIs, servers, watchers, and REPLs.
- `kitty-use wait` supports `seconds`, `text`, `gone`, and `stable`; `stable` is only a visible-screen settling heuristic, not command completion.
- `kitty-use screenshot FILE` writes current Kitty OS window pixels to the required output path.
- `kitty-use get-text` and `get-ansi` write the current visible screen from Kitty's current window to stdout by default or to a file with `-o`.
- Visible-window screenshots capture directly when partly visible and use macOS Accessibility `AXRaise` when fully covered.
- `kitty-use status` is human-readable by default; `--json` returns stable operational fields, and `--verbose` adds sanitized Kitty instance hierarchy details with active/focused markers.
- `kitty-use doctor` verifies tools, runtime state, and macOS permissions; `--skip-permission-check` skips active Screen Recording and Accessibility probes.

## Checks

- `uv run python -m compileall src`
- `uv run kitty-use doctor --skip-permission-check`
- `uv run kitty-use start --restart --isolated --cols 80 --rows 24`
- `uv run kitty-use start --restart --visible --isolated --cols 80 --rows 24`
- `uv run kitty-use send 'echo ok{enter}{sleep:0.1}'`
- `uv run kitty-use get-text -o /tmp/kitty-use.txt`
- `uv run kitty-use stop`
