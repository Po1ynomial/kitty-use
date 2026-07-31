# kitty-use

Prototype CLI harness for driving one real Kitty terminal renderer.

It starts one managed Kitty **panel** terminal, sends text/key operations to it, exports screen text/ANSI, captures pixels through macOS `screencapture`, and cleans up.

By default, the panel is kept live in WindowServer with only a 1px sliver on the right edge of the main display. This avoids hidden/minimized lazy-rendering while avoiding normal focus/flicker behavior.

## Requirements

- `kitty`
- `kitten`
- macOS `screencapture` for screenshots
- `uv` for running this Python package

For screenshots on macOS, the app/process that runs `kitty-use` must have Screen Recording permission:

```text
System Settings → Privacy & Security → Screen & System Audio Recording
```

If `screenshot` fails with `could not create image from display` or `could not create image from window`, grant permission and restart the terminal/app running the harness.

Check tools:

```sh
uv run kitty-use doctor
```

## Daemon workflow

Start one managed Kitty panel. By default this loads your normal Kitty config and positions the panel as a 1px right-edge sliver:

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

You can tune the sliver/position:

```sh
uv run kitty-use start --sliver-px 2 --margin-top 80
uv run kitty-use start --visible --margin-left 120 --margin-top 120
```

Send text and special keys:

```sh
uv run kitty-use send "nvim example.txt{enter}"
uv run kitty-use send "iThis sentence was typed by the kitty-use harness."
```

Capture artifacts to the current directory by default. Screenshots capture the live panel directly; no temporary show/hide should be needed in the default panel mode:

```sh
uv run kitty-use screenshot
uv run kitty-use get-text
uv run kitty-use get-ansi
```

Or choose an output directory:

```sh
uv run kitty-use screenshot -o /tmp/kitty-use-demo
uv run kitty-use get-text -o /tmp/kitty-use-demo
uv run kitty-use get-ansi -o /tmp/kitty-use-demo
```

Stop Neovim and quit Kitty:

```sh
uv run kitty-use send "{esc}:wq{enter}"
uv run kitty-use stop
```

## Verified Neovim example

This launches the panel, opens `example.txt` in Neovim, enters insert mode, types a sentence, captures text/ANSI/screenshot artifacts, saves/exits Neovim, and stops the panel:

```sh
uv run kitty-use start --restart --title nvim-example --cols 100 --rows 30
uv run kitty-use send "nvim example.txt{enter}"
uv run kitty-use send "iThis sentence was typed by the kitty-use harness."
uv run kitty-use screenshot -o /tmp/kitty-use-nvim
uv run kitty-use get-text -o /tmp/kitty-use-nvim
uv run kitty-use get-ansi -o /tmp/kitty-use-nvim
uv run kitty-use send "{esc}:wq{enter}"
uv run kitty-use stop
```

Expected artifacts:

```text
/tmp/kitty-use-nvim/screen.png
/tmp/kitty-use-nvim/screen.txt
/tmp/kitty-use-nvim/screen.ansi
```

## Send-script syntax

`kitty-use send` treats ordinary characters as literal text and `{...}` as special key tokens.

Examples:

```sh
uv run kitty-use send "echo hello{enter}"
uv run kitty-use send "{ctrl+c}"
uv run kitty-use send "{up}{enter}"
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

Multiple comma-separated keys are accepted in one token:

```sh
uv run kitty-use send "{escape,ctrl+c}"
```

A small sleep can be embedded when needed:

```sh
uv run kitty-use send "make test{enter}{sleep:1.5}{ctrl+c}"
```

## Commands

```text
kitty-use start       # start one panel-backed managed Kitty terminal
kitty-use stop        # close managed panel/process
kitty-use status      # print saved/observed daemon state
kitty-use send        # send text plus {special} keys
kitty-use screenshot  # capture live panel, write screen.png by default
kitty-use show        # show managed terminal if it has been hidden manually
kitty-use hide        # hide managed terminal; not recommended for screenshot workflows
kitty-use get-text    # write screen.txt by default
kitty-use get-ansi    # write screen.ansi by default
kitty-use ls          # debug raw kitten @ ls JSON
```

## Design notes

- Users do not pass Kitty window ids manually.
- Default backend is `panel`: `kitten panel --edge=none --layer=overlay --focus-policy=not-allowed`.
- Default placement is `main_display_width - sliver_px`, leaving a 1px live sliver on the right edge.
- Default config mode is `user`: Kitty loads its normal config files, such as `~/.config/kitty/kitty.conf`.
- Use `--isolated` to run with `--config NONE`.
- The daemon stores Kitty's target window id and refreshes the macOS `platform_window_id` from `kitten @ ls` before screenshots.
- `screenshot` uses macOS `screencapture -l <platform_window_id>` because the panel remains live-rendered.
- Fully hidden/minimized windows can produce blank/stale pixels on macOS; the sliver strategy avoids that.
- The default output directory for capture operations is the current directory; use `-o DIR` to redirect.
- This is daemon mode only. A deterministic tape/script mode can be layered on later.
