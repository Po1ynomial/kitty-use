# Information notes

This directory contains portable fact notes from research and experiments about terminal rendering harnesses, Kitty, and macOS capture behavior.

## Documents

- [`terminal-rendering-harnesses.md`](terminal-rendering-harnesses.md): existing approaches for terminal/TUI testing, including PTY + headless emulator and real-render harnesses.
- [`macos-window-capture.md`](macos-window-capture.md): macOS window-capture behavior, hidden/minimized window limitations, `screencapture`, CoreGraphics, ScreenCaptureKit, and focus/freshness observations.
- [`kitty-panel-macos.md`](kitty-panel-macos.md): documented and source-inspected Kitty panel behavior on macOS.
- [`kitty-panel-capture-experiments.md`](kitty-panel-capture-experiments.md): empirical facts about Kitty panel placement, hidden/show behavior, slivers, bottom-right 1×1 screenshots, and dynamic offset correction.
- [`kitty-hidden-controller-macos.md`](kitty-hidden-controller-macos.md): hidden Kitty controller pattern for launching normal Kitty OS windows.
- [`kitty-visible-window-macos.md`](kitty-visible-window-macos.md): experiments with normal visible Kitty OS windows, stale captures, focus, and Accessibility raise behavior.

These notes are intended to be understandable without knowing this project's implementation history.
