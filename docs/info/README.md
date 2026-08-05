# Information notes

This directory contains portable fact notes from research and experiments about terminal rendering harnesses, Kitty, and macOS capture behavior.

## Documents

- [`terminal-rendering-harnesses.md`](terminal-rendering-harnesses.md): existing approaches for terminal/TUI testing, including PTY + headless emulator and real-render harnesses.
- [`macos-window-capture.md`](macos-window-capture.md): macOS window-capture behavior, hidden/minimized window limitations, `screencapture`, CoreGraphics, ScreenCaptureKit, and focus/freshness observations.
- [`kitty-panel-macos.md`](kitty-panel-macos.md): documented and source-inspected Kitty panel behavior on macOS.
- [`kitty-panel-capture-experiments.md`](kitty-panel-capture-experiments.md): empirical facts about Kitty panel placement, hidden/show behavior, slivers, bottom-right 1×1 screenshots, and dynamic offset correction.
- [`kitty-hidden-controller-macos.md`](kitty-hidden-controller-macos.md): hidden Kitty controller pattern for launching normal Kitty OS windows.
- [`kitty-visible-window-macos.md`](kitty-visible-window-macos.md): experiments with normal visible Kitty OS windows, stale captures, focus, and Accessibility raise behavior.
- [`kitty-remote-shell-control.md`](kitty-remote-shell-control.md): Kitty remote-control facts for alternate-screen detection, shell idleness, foreground processes, command exit status, and shell-integration output regions.
- [`kitty-framebuffer-capture.md`](kitty-framebuffer-capture.md): Kitty internal thumbnail/framebuffer capture path using a no-UI remote-control kitten, plus the hidden-panel Retina initialization workaround.

These notes are intended to be understandable without knowing this project's implementation history.

## Writing information notes

Information notes should be standalone, self-contained documents. A reader should not need this project's implementation history, slice notes, runtime state, or local conventions to understand the fact being recorded.

Keep each note focused on one particular idea, topic, or fact learned through wear and tear: an online search, documentation investigation, source-code reading session, or experiment. Prefer recording the evidence, constraints, commands, observations, and conclusion for that one topic over mixing several loosely related findings.

It is fine to refer to public knowledge such as product documentation, source-file names, public links, command manuals, and API references. Avoid depending on project-specific shorthand unless the note defines it locally.
