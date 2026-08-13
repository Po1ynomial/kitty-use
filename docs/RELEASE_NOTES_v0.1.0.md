# kitty-use v0.1.0

First public release of `kitty-use`, a macOS CLI for driving a controlled Kitty instance and capturing rendered terminal state.

## Highlights

- Start isolated hidden panels or normal visible Kitty windows.
- Send literal text and special key sequences.
- Run shell commands with Kitty-native prompt and exit-status observation.
- Wait for text, disappearance, or screen stability.
- Export plain-text and ANSI screen snapshots.
- Capture hidden or visible Kitty framebuffers as opaque PNG files without macOS Screen Recording or Accessibility permission.
- Diagnose tools, runtime state, daemon reachability, and opt-in end-to-end framebuffer support.

## Compatibility

- macOS only for this release.
- Tested on Apple Silicon with macOS 26.2 and Kitty 0.48.2.
- Other Kitty versions may work. Screenshot support uses an internal Kitty framebuffer callback, so `kitty-use doctor --capture` is the authoritative compatibility check.
- Requires Python 3.14 or newer; installation through `uv tool install` is recommended.

## Known limitations

- Linux, Windows, Intel macOS, and older macOS releases have not been tested.
- `wait stable` detects visible-screen settling; it does not prove that a silent command completed.
- `shell` is intended for an idle supported shell prompt. Use `send` and `shell --no-wait` for persistent or interactive programs.
- Runtime state is local to one managed Kitty instance.
