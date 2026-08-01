# Kitty hidden controller on macOS

## Scope

Facts from experiments with Kitty 0.48.1 on macOS about using one hidden Kitty process as a remote-control controller for normal visible Kitty OS windows.

This pattern is useful when a tool needs to create and control a real Kitty-rendered window without launching a separate visible app instance for every target window.

## Starting a hidden controller

A Kitty process can be started hidden while listening on a remote-control socket:

```sh
kitty --start-as=hidden \
  --listen-on unix:/tmp/kitty-hidden-controller/kitty.sock \
  --config NONE \
  -o allow_remote_control=socket-only \
  -o macos_hide_from_tasks=yes \
  -o macos_quit_when_last_window_closed=yes \
  /bin/zsh
```

Notes:

- `--start-as=hidden` prevents the initial controller window from appearing normally.
- `--listen-on` creates the remote-control endpoint.
- `allow_remote_control=socket-only` allows control through that socket.
- `macos_hide_from_tasks=yes` hides Kitty from the Dock and app switcher/task UI.
- `macos_quit_when_last_window_closed=yes` lets the controller process exit when its windows are closed.

Wait for the controller to become available:

```sh
kitten @ --to unix:/tmp/kitty-hidden-controller/kitty.sock ls
```

## Launching a visible target OS window

The hidden controller can launch a normal visible Kitty OS window in the same Kitty process:

```sh
kitten @ --to unix:/tmp/kitty-hidden-controller/kitty.sock launch \
  --type=os-window \
  --cwd "$PWD" \
  --title kitty-visible-target \
  --os-window-title kitty-visible-target \
  /bin/zsh
```

Observed behavior:

- The launched target is a normal draggable/resizable macOS window.
- The launch focuses the new target window when `--dont-take-focus` is not used.
- The returned stdout is the Kitty window id for the launched terminal window.
- `kitten @ ls` reports the target's enclosing OS window, including `platform_window_id` on macOS.
- The target remains controllable through the hidden controller socket.

## Dock and window recovery behavior

With `macos_hide_from_tasks=yes` on the controller, observed behavior was:

- No extra Dock icon appeared for the hidden controller/target.
- The visible target did not appear as a separate item in the Dock icon right-click window list.
- The visible target was not reachable through `Cmd+`` app-window cycling.

Consequence:

- This avoids Dock/task-switcher clutter.
- It also means a user can lose the target behind other windows and may not have a normal macOS recovery path.
- Tools using this pattern should consider a command such as `reveal`, `raise`, or `focus` to recover the target window.

## Resizing

The launched OS window can be resized through Kitty remote control:

```sh
kitten @ --to unix:/tmp/kitty-hidden-controller/kitty.sock resize-os-window \
  --match id:TARGET_WINDOW_ID \
  --unit=cells \
  --width 100 \
  --height 30
```

This controls the OS window size in terminal cells when the window manager allows it.

## Cleanup

The target and controller can be closed through remote control:

```sh
kitten @ --to unix:/tmp/kitty-hidden-controller/kitty.sock close-window \
  --match all \
  --ignore-no-match
```

The controller process can also be terminated by its process id if needed.

## Caveats

- These facts were observed on macOS with Kitty 0.48.1.
- Dock/app-switcher behavior is macOS- and Kitty-version-sensitive and should be rechecked when upgrading.
- This pattern depends on Kitty remote control being enabled on the controller socket.
- If user recoverability matters more than Dock cleanliness, `macos_hide_from_tasks=no` may be preferable, but that changes task-switcher/Dock behavior.
