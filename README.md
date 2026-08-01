# kitty-use

Prototype CLI harness for driving one real Kitty terminal renderer.

It starts one managed Kitty terminal, sends text/key operations to it, exports screen text/ANSI, captures pixels through macOS `screencapture`, and cleans up.

By default, the managed terminal is a hidden Kitty **panel**. When taking a screenshot, `kitty-use` recalculates the current display size, measures the panel's actual macOS window offset, moves the panel so only a 1×1 pixel corner is on-screen at the bottom-right, briefly shows it to force fresh rendering, captures it, then hides it again.

With `start --visible`, the managed terminal is a normal draggable Kitty OS window launched from a hidden controller process. If that visible window is fully covered during screenshot, `kitty-use` uses macOS Accessibility `AXRaise` to bring it forward without taking keyboard focus before capturing.

## Requirements

- `kitty`
- `kitten`
- macOS `screencapture` for screenshots
- macOS Accessibility permission when `--visible` screenshots need to raise a fully covered window
- `uv` for running this Python package

For screenshots on macOS, the app/process that runs `kitty-use` must have Screen Recording permission:

```text
System Settings → Privacy & Security → Screen & System Audio Recording
```

For `--visible` screenshots of a fully covered window, the app/process that runs `kitty-use` may also need Accessibility permission:

```text
System Settings → Privacy & Security → Accessibility
```

Check tools, runtime state, Screen Recording permission, and Accessibility permission:

```sh
uv run kitty-use doctor
```

`doctor` captures and discards a temporary 1×1 pixel screenshot, which may trigger the macOS Screen Recording permission prompt. It also queries System Events, which may trigger the macOS Accessibility permission prompt. To skip only the active Screen Recording check:

```sh
uv run kitty-use doctor --skip-screen-check
```

## Daemon workflow

Start one managed hidden Kitty panel. By default this loads your normal Kitty config and hides the panel after launch:

```sh
uv run kitty-use start --cols 100 --rows 30
```

For human inspection, start a normal draggable Kitty window:

```sh
uv run kitty-use start --visible --cols 100 --rows 30
```

For deterministic/no-user-config runs, ignore `~/.config/kitty/kitty.conf`:

```sh
uv run kitty-use start --isolated --cols 100 --rows 30
```

Send text and special keys:

```sh
uv run kitty-use send "nvim example.txt{enter}"
uv run kitty-use send "iThis sentence was typed by the kitty-use harness."
```

Capture artifacts. For the hidden panel backend, `screenshot` briefly shows a 1×1 bottom-right panel corner, captures, then hides it again. For `--visible`, it captures the normal Kitty window directly and raises it without focus only when fully covered. `get-text` and `get-ansi` write to stdout by default; pass `-o` to write a file:

```sh
uv run kitty-use screenshot              # ./screen.png
uv run kitty-use get-text                # stdout
uv run kitty-use get-ansi                # stdout
uv run kitty-use screenshot -o /tmp/a.png
uv run kitty-use get-text -o /tmp/a.txt
uv run kitty-use get-ansi -o /tmp/a.ansi
```

Stop Neovim and quit Kitty:

```sh
uv run kitty-use send "{esc}:wq{enter}"
uv run kitty-use stop
```

## Verified Neovim example

```sh
uv run kitty-use start --restart --cols 100 --rows 30
uv run kitty-use send "nvim example.txt{enter}"
uv run kitty-use send "iThis sentence was typed by the kitty-use harness."
uv run kitty-use screenshot -o /tmp/kitty-use-nvim/screen.png
uv run kitty-use get-text -o /tmp/kitty-use-nvim/screen.txt
uv run kitty-use get-ansi -o /tmp/kitty-use-nvim/screen.ansi
uv run kitty-use send "{esc}:wq{enter}"
uv run kitty-use stop
```

## Send-script syntax

`kitty-use send` treats ordinary characters as literal text and `{...}` as special key tokens. Use `{sleep:SECONDS}` to pause inside a simple send script.

Examples:

```sh
uv run kitty-use send "echo hello{enter}"
uv run kitty-use send "{ctrl+c}"
uv run kitty-use send "{up}{enter}"
uv run kitty-use send "make test{enter}{sleep:1.5}{ctrl+c}"
uv run kitty-use send "{{literal braces}}"
uv run kitty-use send --literal "{not a special token}"
```

Common key tokens:

```text
{enter} {esc} {tab} {backspace} {delete}
{up} {down} {left} {right} {home} {end}
{pageup} {pagedown}
{ctrl+c} {ctrl+d} {alt+x}
```

Sleep token:

```text
{sleep:1} {sleep:1.5}
```

## Commands

```text
kitty-use doctor [--skip-screen-check]
kitty-use start [--restart] [--cwd DIR] [--shell SHELL] [--cols N] [--rows N] [--visible] [--json] [--config PATH | --isolated]
kitty-use stop
kitty-use status [--json]
kitty-use send [--literal] SCRIPT
kitty-use screenshot [-o FILE]
kitty-use get-text [-o FILE] [--extent EXTENT] [--cursor] [--preserve-wraps]
kitty-use get-ansi [-o FILE] [--extent EXTENT] [--cursor] [--preserve-wraps]
kitty-use debug-ls [-o FILE]
```

## Design notes

- Users do not pass Kitty window ids manually.
- There is one global daemon instance per user.
- Default backend is `panel`: `kitten panel --edge=none --layer=overlay --focus-policy=not-allowed`.
- `--visible` backend is `window`: a hidden Kitty controller plus a normal draggable Kitty OS window.
- Default operation keeps the panel hidden. Screenshots briefly expose a measured 1×1 bottom-right pixel to force fresh rendering.
- Default config mode is `user`: Kitty loads its normal config files, such as `~/.config/kitty/kitty.conf`.
- Use `--isolated` to run with `--config NONE`.
- `screenshot` uses macOS `screencapture -l <platform_window_id>`.
- Panel screenshots measure the current panel offset and temporarily show the panel at the current display's bottom-right 1×1 position.
- Visible-window screenshots capture directly when the window is at least partly visible; when fully covered, they use Accessibility `AXRaise` to refresh rendering without moving keyboard focus.
- Fully hidden/minimized/covered windows can produce blank/stale pixels on macOS; the panel and visible-window strategies avoid that in different ways.
- This is daemon mode only. A deterministic tape/script mode can be layered on later.
