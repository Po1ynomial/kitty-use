# Context

## Kitty terminology

`kitty-use` follows Kitty's hierarchy and terminology:

```text
OS window
  tab
    window
```

Terminology choices:

- **OS window** means Kitty's top-level operating-system window or panel. On macOS this has a `platform_window_id` for native window metadata; screenshots now use Kitty's framebuffer capture path instead of macOS window capture.
- **Tab** means a Kitty tab inside an OS window.
- **Window** means Kitty's terminal window/pane inside a tab. This follows Kitty's own remote-control terminology, even though other tools may call this a pane.

`kitty-use` controls one Kitty instance through its remote-control socket (`kitten @ --to ...`). Within that instance, commands should follow Kitty's current active/focused OS window, tab, and window instead of maintaining a separate `target` or `default` selection model. Live hierarchy metadata comes from `kitten @ ls` at command time; runtime state is only the connection/ownership anchor for the controlled instance.

Current behavior starts a controlled instance with one initial OS window/tab/window, but the model should preserve Kitty's hierarchy so future slices can support Kitty multiplexing: tab/window creation, layout changes, and focus switching.
