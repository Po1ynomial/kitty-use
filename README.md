# kitty-use

`kitty-use` is a CLI tool for driving a controlled Kitty instance and capturing what it renders.

Use it to send text/key input to Kitty's current active window, read back plain text or ANSI output, and take macOS screenshots of the current OS window.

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

## Requirements

- macOS
- `kitty` and `kitten` on `PATH`
- macOS `screencapture` for screenshots
- `uv` for installing from this checkout

For screenshots, the terminal/app that runs `kitty-use` must have Screen Recording permission:

System Settings → Privacy & Security → Screen & System Audio Recording

For covered `--visible` window screenshots, the terminal/app that runs `kitty-use` may also need Accessibility permission:

System Settings → Privacy & Security → Accessibility

Run doctor first to check tools, runtime state, Screen Recording permission, and Accessibility permission:

```sh
kitty-use doctor
```

`doctor` captures and discards a temporary 1×1 pixel screenshot, which may trigger the macOS Screen Recording permission prompt. It also queries System Events, which may trigger the macOS Accessibility permission prompt.

To skip active permission checks that may trigger macOS prompts:

```sh
kitty-use doctor --skip-permission-check
```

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
- `screenshot` requires an output path so it never overwrites a default file by accident.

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

When a visible window is fully covered, `screenshot` uses macOS Accessibility `AXRaise` to refresh it without taking keyboard focus before capture.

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

Capture pixels:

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
kitty-use doctor [--skip-permission-check]
kitty-use start [--restart] [--cwd DIR] [--shell SHELL] [--cols N] [--rows N] [--visible] [--json] [--config PATH | --isolated]
kitty-use stop
kitty-use status [--json] [--verbose]
kitty-use send [--literal] SCRIPT
kitty-use shell [--timeout SECONDS] [--interval SECONDS] [--no-wait] [--force] COMMAND
kitty-use wait {seconds,text,gone,stable} ...
kitty-use screenshot FILE
kitty-use get-text [-o FILE] [--cursor] [--preserve-wraps]
kitty-use get-ansi [-o FILE] [--cursor] [--preserve-wraps]
```

## Troubleshooting

### `doctor` reports Screen Recording failure

Grant Screen Recording permission to the terminal/app running `kitty-use`, restart that terminal/app, then rerun:

```sh
kitty-use doctor
```

### `doctor` warns about Accessibility

Grant Accessibility permission to the terminal/app running `kitty-use` if you need reliable screenshots of fully covered `--visible` windows.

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

Research notes and macOS/Kitty experiment records live under `docs/info/`.
