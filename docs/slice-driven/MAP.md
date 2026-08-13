# Map

## Current Shape

- `src/kitty_use/cli.py` — argparse parser and command dispatch; package script entrypoint calls `main`.
- `src/kitty_use/panel.py` — Kitty lifecycle: hidden panel backend, visible window backend, start, stop, and default shell.
- `src/kitty_use/kitty.py` — `kitten @` remote-control helpers and live active OS window/tab/window resolution.
- `src/kitty_use/state.py` — XDG runtime paths and minimal schema-version/pid/socket/start-time state validation, load/save/cleanup.
- `src/kitty_use/capture.py` — screenshot command flow using Kitty's framebuffer callback helper.
- `src/kitty_use/_framebuffer_capture_kitten.py` — no-UI custom kitten executed inside Kitty to write framebuffer PNGs.
- `src/kitty_use/send_script.py` — `{key}` and `{sleep:SECONDS}` parsing plus send command.
- `src/kitty_use/shell.py` — shell command runner using Kitty foreground process, prompt, and exit-status state.
- `src/kitty_use/snapshots.py` — get-text/get-ansi snapshot commands and output path helper.
- `src/kitty_use/wait.py` — wait command modes for seconds, visible text appearance/disappearance, and screen settling.
- `src/kitty_use/status.py` — human-readable/JSON status formatting, including sanitized Kitty instance hierarchy for `--verbose`.
- `src/kitty_use/doctor.py` — prerequisite/runtime reporting and optional active capture dispatch.
- `src/kitty_use/doctor_capture.py` — isolated hidden-panel framebuffer probe and signal-based PNG validation.
- `src/kitty_use/__init__.py` and `src/kitty_use/__main__.py` — thin entrypoints.

## Current Behavior

- `kitty-use start` creates one hidden Kitty panel daemon without explicit placement, using user config by default or `--isolated`.
- `kitty-use start --visible` creates a hidden Kitty controller and a normal draggable Kitty OS window.
- `kitty-use send` sends text, key tokens, and `{sleep:SECONDS}` pauses to Kitty's current active window in the controlled instance.
- `kitty-use shell COMMAND` runs a command at the current Kitty shell prompt, refuses likely TUI/non-shell states by default, and waits for Kitty to report the shell idle again; use `--no-wait` for persistent TUIs, servers, watchers, and REPLs.
- `kitty-use wait` supports `seconds`, `text`, `gone`, and `stable`; `stable` is only a visible-screen settling heuristic, not command completion.
- `kitty-use screenshot FILE.png` writes an opaque PNG of the current Kitty OS window from Kitty's rendered framebuffer using Kitty's PNG encoder, flattening transparent pixels over the terminal background; it does not require macOS `screencapture`, Screen Recording, Accessibility, focus, or window visibility.
- `kitty-use get-text` and `get-ansi` write the current visible screen from Kitty's current window to stdout by default or to a file with `-o`.
- Commands derive current Kitty OS window/tab/window metadata live from `kitten @ ls`; runtime state keeps only schema version, pid, socket, and start time. Schema-2 state is reduced to that identity so old instances can still be stopped. Runtime logs use the fixed `kitty.log` path; the runtime directory is mode `0700`, state/log files are `0600`, and Kitty starts with a `0077` umask for its socket.
- Failed starts close the partial Kitty instance, terminate its process group, and remove partial runtime files before returning an error.
- `kitty-use status` is human-readable by default; `--json` returns live operational fields, and `--verbose` adds sanitized Kitty instance hierarchy details with active/focused markers.
- `kitty-use doctor` verifies tools, runtime state, and live daemon reachability without taking a screenshot. `doctor --capture` launches a temporary isolated fixed-size hidden panel and validates PNG structure, opacity, and broad truecolor render signals through the real capture path; it does not use golden-image matching or normal runtime state.

## Checks

- `uv run python -m unittest discover -s tests -v` — focused critical lifecycle regressions
- `uv run python -m compileall src tests`
- `KITTY_USE_CLI="$(pwd)/.venv/bin/kitty-use" scripts/smoke-release.sh` — destructive local release smoke; replaces and stops normal runtime state
- `uv run kitty-use doctor`
- `uv run kitty-use doctor --capture`
- `uv run kitty-use start --restart --isolated --cols 80 --rows 24`
- `uv run kitty-use start --restart --visible --isolated --cols 80 --rows 24`
- `uv run kitty-use send 'echo ok{enter}{sleep:0.1}'`
- `uv run kitty-use get-text -o /tmp/kitty-use.txt`
- `uv run kitty-use stop`
