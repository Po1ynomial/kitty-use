# Kitty panel capture experiments on macOS

## Scope

Portable experimental facts about using Kitty 0.48.1 `kitten panel` as a controllable render surface on macOS. The goal was to determine how to get fresh screenshots with minimal user-visible exposure.

## Baseline panel command

A controllable panel can be launched with:

```sh
kitten panel \
  --edge=none \
  --layer=overlay \
  --focus-policy=not-allowed \
  --lines=24 \
  --columns=80 \
  --margin-left=120 \
  --margin-top=120 \
  --listen-on=unix:/tmp/panel.sock \
  -o allow_remote_control=socket-only \
  zsh
```

Remote control works through the socket:

```sh
kitten @ --to unix:/tmp/panel.sock send-text --match id:1 'echo hello'
kitten @ --to unix:/tmp/panel.sock send-key --match id:1 enter
kitten @ --to unix:/tmp/panel.sock get-text --match id:1
kitten @ --to unix:/tmp/panel.sock ls
```

The enclosing macOS window id is reported by `kitten @ ls` as `platform_window_id`.

## `screencapture -l` works for visible panels

For a visible panel with a valid `platform_window_id`:

```sh
screencapture -x -l PLATFORM_WINDOW_ID screen.png
```

Observed behavior:

- capture succeeds;
- output is a full panel image, not only the visible portion;
- output includes fresh terminal updates sent by Kitty remote control.

## Fully off-screen panels fail with `screencapture`

A panel placed far outside the display, for example:

```sh
kitten panel \
  --edge=none \
  --margin-left=5000 \
  --margin-top=5000 \
  ...
```

had CoreGraphics bounds similar to:

```text
x=5000 y=5028 w=884 h=580 onscreen=true
```

`kitten @ get-text` still reported updated text, but:

```sh
screencapture -x -l PLATFORM_WINDOW_ID screen.png
```

failed with:

```text
could not create image from window
```

A simple ScreenCaptureKit `SCScreenshotManager` helper also failed for this fully off-screen panel in local experiments with:

```text
SCStreamErrorDomain Code=-3811
```

## A 1-pixel visible sliver is enough

A panel placed so that only one pixel column remains inside the display captured successfully.

Example on a 2560×1440 display:

```text
panel bounds: x=2559 y=148 w=882 h=554
```

Although only a 1-pixel vertical sliver was visible, both:

```sh
screencapture -x -l PLATFORM_WINDOW_ID screen.png
```

and a ScreenCaptureKit one-shot helper captured the full panel content.

Repeated test:

1. send `echo fresh one`;
2. capture;
3. send `echo fresh two after capture`;
4. capture again.

Observed behavior:

- second screenshot included both updates;
- captures were fresh;
- `kitten @ get-text` and PNG artifacts agreed.

## Top-left 1×1 placement failed because negative margins clamp

Attempting to leave only a bottom-right corner visible at the top-left by using negative margins did not work.

Examples:

```sh
kitten panel --edge=none --margin-left=-881 --margin-top=-553 ...
```

or remote moving an existing panel:

```sh
kitten @ --to unix:/tmp/panel.sock resize-os-window \
  --match id:1 \
  --action=os-panel \
  --incremental \
  edge=none margin-left=-881 margin-top=-580
```

Observed CoreGraphics bounds after these attempts:

```text
x=0 y=28 w=882 h=554
```

Instead of leaving a 1×1 top-left pixel visible, Kitty/macOS clamped the panel to the visible top-left region, exposing the entire panel.

## Bottom-right 1×1 placement works

Placing a panel so that only its top-left pixel is visible at the bottom-right of the display works.

Example on a 2560×1440 display:

```text
bounds: x=2559 y=1439 w=882 h=554
```

Observed behavior:

- `screencapture -l` succeeded;
- `get-text` worked;
- repeated screenshots after additional remote input were fresh.

This reduces visible exposure from a 1-pixel-wide vertical strip to a single screen pixel.

## Hidden panel receives terminal updates

A panel can be hidden with:

```sh
kitten @ --to unix:/tmp/panel.sock resize-os-window \
  --match id:1 \
  --action hide
```

While hidden, remote input and text export still work:

```sh
kitten @ --to unix:/tmp/panel.sock send-text --match id:1 'echo hidden update'
kitten @ --to unix:/tmp/panel.sock send-key --match id:1 enter
kitten @ --to unix:/tmp/panel.sock get-text --match id:1
```

Observed behavior:

- hidden panel state updates were visible in `get-text`;
- a subsequent show/capture included the hidden updates as fresh pixels.

## Hide/show/capture/hide strategy works

Tested sequence:

1. launch panel at bottom-right 1×1 placement;
2. hide panel;
3. send commands while hidden;
4. move panel to bottom-right 1×1 placement;
5. show panel;
6. wait briefly;
7. run `screencapture -x -l PLATFORM_WINDOW_ID screen.png`;
8. hide panel.

Observed behavior:

- screenshot contained updates sent while hidden;
- panel returned to `onscreen=false` after hiding;
- `screencapture` succeeded;
- a delay of `0`, `0.05`, and `0.10` seconds after show all worked in local tests, but `0.05` seconds is a safer default.

## Panel margin does not equal CoreGraphics window origin

For `--edge=none`, panel placement is specified with `--margin-left` and `--margin-top`, but actual CoreGraphics window bounds can include a display-dependent offset.

Example monitor case:

```text
requested margin-top=1411
actual bounds y=1439
offset_y=28
```

Example MacBook display case:

```text
CGDisplayBounds: 0 0 1710 1107
requested margin-top=1078
actual bounds y=1110
offset_y=32
```

The second case failed because `y=1110` is below the `1107`-pixel-tall display; no pixel was actually visible.

Corrected MacBook example:

```text
requested margin-top=1074
actual bounds y=1106
```

With `y=1106`, exactly one row is visible on a 1107-pixel-high display and `screencapture` succeeds.

Conclusion:

- The offset is not a visible titlebar.
- It appears to be an effect of macOS/Kitty panel frame/safe-area/anchoring behavior.
- It varies across displays.
- Robust tooling should measure actual CoreGraphics bounds and derive the effective offset dynamically.

## Other panel edge anchors are not suitable for a 1×1 corner

Tested alternatives:

```sh
--edge=right
--edge=bottom
```

Observed bounds on a 1710×1107 MacBook display:

```text
edge=right  -> x=827 y=33  w=884  h=1075
edge=bottom -> x=0   y=528 w=1710 h=580
```

These anchors stretch the panel along an edge rather than positioning a normal panel rectangle with a 1×1 visible corner. `--edge=none` is the useful anchor for precise rectangle placement, provided dynamic offset correction is used.

## Dynamic offset correction

Robust placement algorithm:

1. Keep the panel hidden during normal operation.
2. Store the last requested margins in state.
3. Before screenshot, read actual CoreGraphics bounds for `platform_window_id` while hidden.
4. Compute:

   ```text
   offset_x = actual_x - stored_margin_left
   offset_y = actual_y - stored_margin_top
   ```

5. Read current main display bounds.
6. Compute corrected bottom-right margins:

   ```text
   margin_left = display_x + display_width  - 1 - offset_x
   margin_top  = display_y + display_height - 1 - offset_y
   ```

7. Move panel while hidden.
8. Show briefly.
9. Capture by `screencapture -l`.
10. Hide again.
11. Persist `offset_x` and `offset_y` for diagnostics and later calls.

This handles monitor changes and display-dependent panel offsets better than hardcoding a vertical inset.

## Useful inspection commands

Read Kitty state:

```sh
kitten @ --to unix:/tmp/panel.sock ls > ls.json
```

Read visible terminal text:

```sh
kitten @ --to unix:/tmp/panel.sock get-text --match id:1
```

Show/hide panel:

```sh
kitten @ --to unix:/tmp/panel.sock resize-os-window --match id:1 --action show
kitten @ --to unix:/tmp/panel.sock resize-os-window --match id:1 --action hide
```

Move/reconfigure panel:

```sh
kitten @ --to unix:/tmp/panel.sock resize-os-window \
  --match id:1 \
  --action=os-panel \
  --incremental \
  edge=none margin-left=2559 margin-top=1439
```

Capture by macOS window id:

```sh
screencapture -x -l PLATFORM_WINDOW_ID screen.png
```
