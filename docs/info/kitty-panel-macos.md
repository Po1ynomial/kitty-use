# Kitty panels on macOS

## Scope

Facts about Kitty 0.48.1 `kitten panel` behavior on macOS, based on Kitty's installed help/man pages and source inspection.

## Facts

- `kitten panel` creates a desktop panel, not a normal draggable macOS application window.
- Panel placement is controlled by Kitty panel settings such as `--edge`, `--margin-left`, `--margin-top`, `--lines`, and `--columns`.
- Existing panels can be moved or reconfigured with Kitty remote control:

  ```sh
  kitten @ --to unix:/path/to/socket resize-os-window \
    --match id:WINDOW_ID \
    --action=os-panel \
    --incremental \
    edge=none margin-left=120 margin-top=80
  ```

- `resize-os-window --action=show`, `hide`, and `toggle-visibility` can show/hide a panel, but they do not turn it into a normal app window.
- On macOS, panel `--layer` maps to `NSWindow` levels. The Kitty config option `macos_ns_window_layer` can further tune the panel's window level. This affects stacking/z-order, not draggability.
- Kitty's macOS panel implementation applies panel-like window traits, including:
  - borderless style (`NSWindowStyleMaskBorderless`)
  - hidden title and standard window buttons
  - no shadow
  - non-resizable behavior
  - all-spaces/stationary/cycle-ignored collection behavior

## Consequence

A Kitty panel is suitable for controlled, programmatic placement and hidden/offscreen rendering strategies. It is not suitable for a user-positioned visible harness window because the user cannot drag it like a normal macOS window.

## Reproduction commands

Show panel options:

```sh
kitten panel --help
```

Show remote-control panel reconfiguration options:

```sh
kitten @ resize-os-window --help
```

Relevant installed documentation:

```text
/Applications/kitty.app/Contents/Resources/man/man1/kitten-panel.1
/Applications/kitty.app/Contents/Resources/man/man5/kitty.conf.5
```

Relevant upstream source areas:

```text
kittens/panel/main.py
kitty/glfw.c
glfw/cocoa_window.m
```
