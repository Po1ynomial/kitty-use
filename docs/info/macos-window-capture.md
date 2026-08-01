# macOS window capture behavior

## Scope

Facts about capturing third-party application windows on macOS, with emphasis on terminal windows and Kitty. This document summarizes documented API behavior and local experiments.

## Key distinction

On macOS, these states are not equivalent for capture freshness:

| Window state | Capture freshness expectation |
| --- | --- |
| visible or partially visible | usually fresh |
| occluded but still live | API-dependent; may be fresh with ScreenCaptureKit, can be stale with legacy paths |
| off-screen but unminimized | supported by ScreenCaptureKit in Apple material, but app/compositor behavior can vary |
| hidden via app/window hiding | not guaranteed; can be stale or blank |
| minimized | no fresh live frames expected |

## Minimized windows

Documented behavior from Apple material:

- A minimized `NSWindow` leaves the normal screen list and is represented by a Dock miniwindow image.
- ScreenCaptureKit streams pause when a source window is minimized and resume only after it is unminimized.
- There is no public API that forces a minimized third-party window to render fresh pixels.

Consequences:

- `screencapture -l WINDOW_ID` can fail, return blank output, or return stale output for minimized windows.
- `CGWindowListCreateImage` historically allowed window-image capture but is deprecated and not reliable for minimized live content.
- ScreenCaptureKit is the recommended modern capture framework, but it does not make minimized windows produce fresh frames.

## Hidden windows

Hidden windows are not documented as reliable live-render sources.

Observed behavior with Kitty on macOS:

- `kitten @ get-text` continues to report updated terminal text while a Kitty panel/window is hidden.
- Pixel capture of a hidden Kitty window can produce blank or stale pixels.
- Showing the window briefly can force fresh rendering before capture.

## Legacy command-line capture

macOS provides:

```sh
screencapture -x -l WINDOW_ID output.png
```

Relevant behavior observed:

- Works for normal visible windows by CoreGraphics window id.
- Works for Kitty panel windows that are at least partially visible.
- Fails with `could not create image from window` when the target window has no visible/live pixels from WindowServer's perspective.
- Requires Screen Recording permission for the app/process invoking it.

The `WINDOW_ID` used by `screencapture -l` is the CoreGraphics window id. Kitty reports the enclosing macOS window id as `platform_window_id` in `kitten @ ls`.

## CoreGraphics window metadata

`CGWindowListCopyWindowInfo` can read window metadata including:

- `kCGWindowNumber` — CoreGraphics window id;
- `kCGWindowBounds` — actual window bounds;
- `kCGWindowOwnerPID`;
- `kCGWindowOwnerName`;
- `kCGWindowIsOnscreen`;
- `kCGWindowLayer`;
- `kCGWindowAlpha`.

These fields are useful for diagnosing whether a target window is actually within the visible display rectangle.

Example Swift snippet for inspection:

```swift
import Foundation
import CoreGraphics

let opts = CGWindowListOption(arrayLiteral: .optionAll, .excludeDesktopElements)
let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] ?? []
for w in list {
    let id = w[kCGWindowNumber as String] ?? "?"
    let owner = w[kCGWindowOwnerName as String] ?? "?"
    let onscreen = w[kCGWindowIsOnscreen as String] ?? "?"
    let bounds = w[kCGWindowBounds as String] ?? [:]
    print(id, owner, onscreen, bounds)
}
```

## ScreenCaptureKit

Apple recommends ScreenCaptureKit for modern macOS window/screen capture.

Relevant conceptual flow:

```text
SCShareableContent.windows
  -> find SCWindow by windowID
  -> SCContentFilter(desktopIndependentWindow: window)
  -> SCScreenshotManager for one-shot capture
  -> SCStream for continuous frames
```

Observed with Kitty panels:

- A simple `SCScreenshotManager` helper captured visible Kitty panel windows successfully.
- The same helper failed for a fully off-screen Kitty panel in local experiments with `SCStreamErrorDomain Code=-3811`.
- Therefore, ScreenCaptureKit is not a universal replacement for keeping Kitty surfaces live-rendered in every off-screen/panel state.

## Focus and freshness

Experiments with normal Kitty OS windows showed:

- A partially visible unfocused Kitty window could be captured fresh by `screencapture -l`.
- A fully covered unfocused Kitty window could produce stale pixels.
- `kitten @ resize-os-window --action=show` did not necessarily refresh a fully covered normal window.
- `kitten @ focus-window` refreshed the window but stole keyboard focus.
- macOS Accessibility `AXRaise` refreshed a fully covered Kitty window without moving keyboard focus in local tests, but requires Accessibility permission.

## Practical policies

### If only text is needed

Use terminal-native text export such as:

```sh
kitten @ get-text
kitten @ get-text --ansi
```

This remains useful even when pixels are stale.

### If pixels are needed

Prefer a window state that is briefly visible/live to WindowServer before capture.

Known working strategy for Kitty panels:

1. Keep the panel hidden during normal operation.
2. Before capture, compute a placement with a 1×1 pixel visible at the bottom-right of the current display.
3. Show the panel briefly to force fresh rendering.
4. Capture by `screencapture -l WINDOW_ID`.
5. Hide the panel again.

This avoids relying on hidden/minimized rendering while minimizing visible exposure.

## Permissions

- Screen Recording permission is required for screenshots.
- Accessibility permission is required for UI scripting/AX-based raise/unminimize/focus management.
- Automation permission may be required for AppleScript that controls other apps such as Finder or System Events.
