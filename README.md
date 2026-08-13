# kitty-use

`kitty-use` is a CLI tool for driving a controlled Kitty instance and capturing what it renders.

Use it to send text/key input to Kitty's current active window, read back plain text or ANSI output, and capture Kitty's rendered framebuffer for the current OS window.

## Install

From this checkout:

```sh
uv tool install .
```

For development, install it editable so local source changes are reflected immediately:

```sh
uv tool install -e . --force
```

After installation, run the CLI directly:

```sh
kitty-use --help
```

## Requirements and compatibility

- macOS
- Python 3.14 or newer
- `kitty` and `kitten` on `PATH`
- `uv` for installing from this checkout

The first release is tested on Apple Silicon with macOS 26.2 and Kitty 0.48.2. Other Kitty versions may work. Screenshot capture uses Kitty's internal framebuffer thumbnail callback rather than a stable public API, so run `kitty-use doctor --capture` as the authoritative compatibility check. Linux, Windows, Intel macOS, and older macOS releases are not tested yet.

Screenshots use Kitty's internal framebuffer thumbnail callback through remote control and Kitty's built-in PNG encoder. They capture the current Kitty OS window as a PNG and do not use macOS `screencapture` or require Screen Recording/Accessibility permission. Screenshot output paths must end in `.png`.

Screenshot capture does not show, move, uncover, or focus the Kitty OS window. Hidden panels start without explicit placement; earlier macOS capture and Retina-placement investigations remain archived under `docs/info/`.

Runtime state stores only its schema version, the Kitty process id, remote-control socket, and start time. Current OS window/tab/window metadata is read live from `kitten @ ls`. The runtime directory and its state, log, and socket are created for access by the current user only.

Run doctor to check tools, runtime state, and live daemon reachability:

```sh
kitty-use doctor
```

Add `--capture` for an isolated end-to-end screenshot check:

```sh
kitty-use doctor --capture
```

The active check starts a temporary hidden Kitty panel with `--config NONE` and a fixed cell size, renders broad truecolor probe bands, captures through the normal framebuffer-PNG path, and validates PNG structure, opacity, and rendered color signals. It uses a unique temporary socket and does not modify normal runtime state. It intentionally avoids pixel-exact golden-image comparison.

## Quick start: drive Vim in a visible Kitty window

This example starts a visible managed Kitty window, opens Vim, writes in a buffer, captures text and pixels, then stops the managed terminal.

```sh
kitty-use start --restart --visible --isolated --cols 100 --rows 30
kitty-use send 'vim{enter}'
kitty-use wait stable
kitty-use send 'iHello from kitty-use.{esc}'
kitty-use wait stable
kitty-use get-text
kitty-use screenshot /tmp/image.png
kitty-use send ':q!{enter}'
kitty-use stop
```

Notes:

- `--visible` uses a normal draggable Kitty window for human inspection.
- `--isolated` starts Kitty with `--config NONE`, which avoids surprises from local Kitty config.
- `get-text` writes to stdout by default.
- `screenshot` requires a `.png` output path so it never overwrites a default file by accident.

Commands follow Kitty's own active/focused OS window, tab, and window inside the controlled instance.

## Terminal modes

### Hidden panel mode

The default mode starts a hidden Kitty panel. Use this when you want automated terminal rendering/capture without a normal visible window.

```sh
kitty-use start --restart --isolated --cols 100 --rows 30
```

### Visible window mode

Visible mode starts a normal draggable Kitty OS window from a hidden controller process. Use this when a human should inspect or reposition the terminal.

```sh
kitty-use start --restart --visible --isolated --cols 100 --rows 30
```

Screenshots read Kitty's rendered framebuffer directly, so they do not need the visible OS window to be uncovered or focused. The current OS window/tab/window is resolved live from Kitty when the command runs.

## Common tasks

Run shell commands when the current Kitty window is at a shell prompt:

```sh
kitty-use shell 'echo hello'
kitty-use shell 'make test' --timeout 60
```

`shell` waits for the shell prompt to return. For persistent or interactive commands such as Vim, Less, Tmux, REPLs, servers, and file watchers, use `--no-wait`, then inspect and interact with the program separately:

```sh
kitty-use shell --no-wait 'vim README.md'
kitty-use wait stable
kitty-use screenshot tmp/vim.png
kitty-use send ':q!{enter}'
```

`shell` checks Kitty's current window before typing: it refuses by default in alternate-screen TUIs and when the foreground process does not look like an idle shell. It prefers Kitty's shell prompt state when available, falls back to foreground-process idleness when needed, and uses Kitty's last command exit status when available. Use `send` for raw TUI keys or non-shell input:

```sh
kitty-use send '{ctrl+c}'
kitty-use send '{up}{enter}'
```

Wait for observable state before capturing:

```sh
kitty-use wait text 'hello'
kitty-use wait gone 'Loading'
kitty-use wait stable
kitty-use wait seconds 0.5
```

`wait stable` means the visible text stopped changing for a short period. It is useful for UI settling, but it does **not** prove that a silent long-running command has completed. Use `shell` for shell-command completion, and prefer `wait text`/`wait gone` when there is a visible completion condition.

Read the current visible screen from Kitty's current active window:

```sh
kitty-use get-text
kitty-use get-text -o screen.txt
kitty-use get-ansi
kitty-use get-ansi -o screen.ansi
```

Capture pixels as a PNG:

```sh
kitty-use screenshot screen.png
```

Screenshot-first inspection loop:

```sh
kitty-use send '{down}{enter}'
kitty-use wait stable
kitty-use screenshot tmp/screen.png
kitty-use get-text -o tmp/screen.txt
```

Inspect and clean up:

```sh
kitty-use status
kitty-use status --verbose   # sanitized Kitty OS window/tab/window details
kitty-use stop
```

## Send-script syntax

`kitty-use send` sends input to Kitty's current active window. It treats ordinary characters as literal text and `{...}` as special key tokens. Use `{sleep:SECONDS}` to pause inside a simple send script.

Examples:

```sh
kitty-use send 'echo hello{enter}'
kitty-use send '{ctrl+c}'
kitty-use send '{up}{enter}'
kitty-use send 'make test{enter}{sleep:1.5}{ctrl+c}'
kitty-use send '{{literal braces}}'
kitty-use send --literal '{not a special token}'
```

Common key tokens:

```text
{enter} {esc} {tab} {backspace} {delete}
{up} {down} {left} {right} {home} {end}
{pageup} {pagedown}
{ctrl+c} {ctrl+d} {alt+x}
```

`{sleep:1.5}` sleeps for 1.5 seconds before inputting the next character.

## Command reference

```text
kitty-use doctor [--capture]
kitty-use start [--restart] [--cwd DIR] [--shell SHELL] [--cols N] [--rows N] [--visible] [--json] [--config PATH | --isolated]
kitty-use stop
kitty-use status [--json] [--verbose]
kitty-use send [--literal] SCRIPT
kitty-use shell [--timeout SECONDS] [--interval SECONDS] [--no-wait] [--force] COMMAND
kitty-use wait {seconds,text,gone,stable} ...
kitty-use screenshot FILE.png
kitty-use get-text [-o FILE] [--cursor] [--preserve-wraps]
kitty-use get-ansi [-o FILE] [--cursor] [--preserve-wraps]
```

## Troubleshooting

### `screenshot` times out waiting for Kitty's framebuffer callback

Upgrade Kitty if your build does not expose `request_callback_with_thumbnail`, then rerun:

```sh
kitty-use screenshot /tmp/image.png
```

### The daemon state is stale

Restart the managed Kitty terminal:

```sh
kitty-use start --restart
```

Or discard runtime state:

```sh
kitty-use stop
```

## Development

Run from the source tree without installing:

```sh
uv run kitty-use --help
```

Run the destructive local release smoke check only when replacing the normal managed instance is safe:

```sh
KITTY_USE_CLI="$(pwd)/.venv/bin/kitty-use" scripts/smoke-release.sh
```

The script runs active framebuffer diagnostics, restarts the normal managed runtime in isolated hidden mode, captures text and PNG artifacts under `/tmp/kitty-use-release-smoke`, and always attempts to stop the instance on exit.

Research notes and macOS/Kitty experiment records live under `docs/info/`.

## License

MIT — see [`LICENSE`](LICENSE).
