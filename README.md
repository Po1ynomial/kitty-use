# kitty-use

Prototype CLI harness for driving one real Kitty terminal renderer.

It starts one managed Kitty **panel** terminal, sends text/key operations to it, exports screen text/ANSI, captures pixels through macOS `screencapture`, and cleans up.

By default, the panel is hidden during normal operation. When taking a screenshot, `kitty-use` recalculates the current display size, measures the panel's actual macOS window offset, moves the panel so only a 1×1 pixel corner is on-screen at the bottom-right, briefly shows it to force fresh rendering, captures it, then hides it again.

## Requirements

- `kitty`
- `kitten`
- macOS `screencapture` for screenshots
- `uv` for running this Python package

For screenshots on macOS, the app/process that runs `kitty-use` must have Screen Recording permission:

```text
System Settings → Privacy & Security → Screen & System Audio Recording
```

Check tools, runtime state, and Screen Recording permission:

```sh
uv run kitty-use doctor
```

`doctor` captures and discards a temporary 1×1 pixel screenshot, which may trigger the macOS Screen Recording permission prompt. To skip that active permission check:

```sh
uv run kitty-use doctor --skip-screen-check
```

## Daemon workflow

Start one managed Kitty panel. By default this loads your normal Kitty config and hides the panel after launch:

```sh
uv run kitty-use start --cols 100 --rows 30
```

For human inspection, place the panel visibly near the top-left:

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

Capture artifacts. `screenshot` briefly shows a 1×1 bottom-right panel corner, captures, then hides it again:

```sh
uv run kitty-use screenshot              # ./screen.png
uv run kitty-use get-text                # ./screen.txt
uv run kitty-use get-ansi                # ./screen.ansi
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
- There is one global daemon/panel instance per user.
- Default backend is `panel`: `kitten panel --edge=none --layer=overlay --focus-policy=not-allowed`.
- Default operation keeps the panel hidden. Screenshots briefly expose a measured 1×1 bottom-right pixel to force fresh rendering.
- Default config mode is `user`: Kitty loads its normal config files, such as `~/.config/kitty/kitty.conf`.
- Use `--isolated` to run with `--config NONE`.
- `screenshot` uses macOS `screencapture -l <platform_window_id>` after measuring the current panel offset and temporarily showing the panel at the current display's bottom-right 1×1 position.
- Fully hidden/minimized windows can produce blank/stale pixels on macOS; the brief show/capture/hide strategy avoids that while minimizing exposure.
- This is daemon mode only. A deterministic tape/script mode can be layered on later.
