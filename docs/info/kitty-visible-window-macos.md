# Kitty visible OS windows on macOS

## Scope

Facts from experiments with Kitty 0.48.1 on macOS using a hidden Kitty controller plus a normal visible Kitty OS window launched by remote control.

The goal of these experiments was to determine whether a visible Kitty window can be user-positioned and screenshotted reliably without unnecessary focus changes.

## Launching a visible OS window from a hidden controller

A hidden Kitty controller can launch a normal visible Kitty OS window in the same Kitty process:

```sh
kitty --start-as=hidden \
  --listen-on unix:/tmp/kitty-visible-exp/kitty.sock \
  --config NONE \
  -o allow_remote_control=socket-only \
  -o macos_hide_from_tasks=yes \
  -o macos_quit_when_last_window_closed=yes \
  /bin/zsh

kitten @ --to unix:/tmp/kitty-visible-exp/kitty.sock launch \
  --type=os-window \
  --cwd "$PWD" \
  --title kitty-visible-target \
  --os-window-title kitty-visible-target \
  /bin/zsh
```

Observed behavior:

- The launched target is a normal draggable/resizable macOS window.
- The launch focuses the new target window when `--dont-take-focus` is not used.
- With `macos_hide_from_tasks=yes` on the controller, the target did not create a separate Dock icon.
- The target also did not appear as a separate window in the Dock icon right-click menu and was not reachable via `Cmd+`` window cycling. This avoids Dock clutter but makes lost-window recovery harder.

## Screenshot behavior

Screenshots were captured by macOS window id:

```sh
screencapture -x -l PLATFORM_WINDOW_ID screen.png
```

The `PLATFORM_WINDOW_ID` was read from `kitten @ ls` as the OS window's `platform_window_id`.

### Partially covered, unfocused window

Procedure:

1. Leave the target Kitty OS window partially visible.
2. Focus another Kitty window.
3. Send a unique marker to the target with `kitten @ send-text` and `kitten @ send-key enter`.
4. Capture using `screencapture -x -l PLATFORM_WINDOW_ID` without show, raise, or focus.

Observed behavior:

- The screenshot was fresh and included the unique marker.
- No explicit focus or raise command was needed.

Conclusion:

- A normal Kitty OS window that is at least partially visible can usually be captured freshly without changing focus.

### Fully covered, unfocused window

Procedure:

1. Fully cover the target Kitty OS window with other windows.
2. Keep another window focused.
3. Send a unique marker to the target.
4. Capture using `screencapture -x -l PLATFORM_WINDOW_ID` without show, raise, or focus.

Observed behavior:

- `kitten @ get-text` showed the target terminal state was updated.
- The screenshot was stale and showed the previous visible content, not the latest marker.

Conclusion:

- A fully covered normal Kitty OS window can suffer the same lazy/stale rendering problem as hidden/minimized windows.

### `resize-os-window --action=show` on a fully covered window

Procedure:

1. Fully cover the target Kitty OS window.
2. Send a unique marker.
3. Run:

   ```sh
   kitten @ --to unix:/tmp/kitty-visible-exp/kitty.sock resize-os-window \
     --match id:TARGET_WINDOW_ID \
     --action=show
   ```

4. Capture by `platform_window_id`.

Observed behavior:

- The screenshot was still stale.

Conclusion:

- `resize-os-window --action=show` is not sufficient to refresh a fully covered visible Kitty OS window.

### `focus-window` on a fully covered window

Procedure:

1. Fully cover the target Kitty OS window.
2. Send a unique marker.
3. Run:

   ```sh
   kitten @ --to unix:/tmp/kitty-visible-exp/kitty.sock focus-window \
     --match id:TARGET_WINDOW_ID
   ```

4. Capture by `platform_window_id`.

Observed behavior:

- The target window came to front.
- Keyboard focus moved to the target window.
- The screenshot was fresh.

Conclusion:

- `focus-window` reliably refreshes the window for screenshot capture, but it steals focus.

### macOS Accessibility `AXRaise` on a fully covered window

Procedure:

1. Fully cover the target Kitty OS window.
2. Keep another window focused.
3. Send a unique marker to the target.
4. Raise the target via Accessibility:

   ```applescript
   tell application "System Events"
     set matches to {}
     repeat with p in application processes whose name is "kitty"
       repeat with w in windows of p
         try
           if (name of w) contains "kitty-visible-target" then
             set end of matches to w
           end if
         end try
       end repeat
     end repeat
     if (count of matches) is 0 then error "No target accessibility window found"
     perform action "AXRaise" of item 1 of matches
   end tell
   ```

5. Capture by `platform_window_id`.

Observed behavior:

- `AXRaise` brought the target window forward enough to refresh rendering.
- The screenshot was fresh and included the latest marker.
- Keyboard focus stayed in the previously focused window.
- This requires Accessibility access for the process running the AppleScript/System Events command.

Conclusion:

- On macOS, Accessibility `AXRaise` is a better recovery action than Kitty `focus-window` when the goal is to refresh a fully covered visible Kitty window without stealing focus.

## Practical policy

For a visible, user-positioned Kitty OS window on macOS:

- If the window is at least partially visible, capture directly by `platform_window_id` without focus or raise.
- If the window is fully covered, direct capture can be stale.
- `resize-os-window --action=show` is not enough to fix full coverage.
- `focus-window` fixes freshness but steals focus.
- Accessibility `AXRaise` fixes freshness without stealing focus, but requires Accessibility permission.

A robust tool can therefore use this policy:

1. Capture directly when the window is visibly exposed.
2. If the window is fully covered or freshness is otherwise suspect, use `AXRaise` and retry/capture.
3. If Accessibility permission is unavailable, ask the user to uncover the window or explicitly allow a focus-stealing fallback.

## Experiment artifacts

The original local experiment artifacts were written under:

```text
/tmp/kitty-use-visible-exp/
```

Run directories included screenshots, `kitten @ ls` JSON, `get-text` output, markers, and frontmost-app checks.
