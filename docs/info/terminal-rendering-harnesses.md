# Terminal rendering harness approaches

## Scope

Portable facts about existing ways to test or inspect terminal applications. This document is not specific to any one project.

## PTY plus headless terminal emulator

A common approach for testing text terminal applications is:

```text
pseudo-terminal process
  -> terminal byte stream with ANSI/VT escape sequences
  -> headless terminal emulator
  -> inspect final screen buffer / serialized terminal state
```

In the Node.js ecosystem, the usual building blocks are:

- `node-pty`: starts a child process behind a real pseudo-terminal so the child behaves as if it is attached to a terminal.
- `@xterm/headless`: parses terminal output and maintains an xterm.js terminal buffer without a browser UI.
- `@xterm/addon-serialize`: serializes xterm.js terminal state to a string or HTML.

Example architecture:

```text
node-pty spawn app
    -> raw ANSI/VT bytes
@xterm/headless Terminal.write(...)
    -> screen buffer
@xterm/addon-serialize
    -> snapshot artifact
```

This is suitable for:

- text layout checks;
- cursor movement;
- basic color/style assertions;
- scripted input through PTY writes;
- fast regression tests.

It is not a full renderer for modern terminal-specific features such as:

- Kitty graphics protocol images;
- terminal-rendered image placement and scaling;
- font fallback and glyph shaping;
- ligatures;
- exact emoji/glyph widths as rendered by a native terminal;
- GPU/compositor behavior.

## Raw ANSI capture

A simpler approach is to capture stdout/stderr bytes directly.

This is suitable for non-interactive CLI output and logs.

It is usually insufficient for interactive TUIs because cursor movement, screen clearing, alternate-screen behavior, wrapping, and terminal resizing make raw bytes difficult to compare to what the user actually saw.

## Real terminal renderer capture

For exact visual behavior, use a real terminal emulator as the renderer.

General shape:

```text
real terminal emulator
  -> run target program in a controlled window/pane
  -> send input through terminal-specific control APIs or OS automation
  -> export text through terminal APIs where available
  -> export pixels through OS screenshot APIs
```

Examples of useful terminal control APIs:

- Kitty remote control: `kitten @ ...`
- WezTerm CLI: `wezterm cli get-text`

For exact pixel output, OS-level screenshot/capture APIs are usually required. Neither Kitty nor WezTerm exposes a universal built-in `save this terminal pane as PNG` command for all rendered contents.

## WezTerm text capture

WezTerm provides:

```sh
wezterm cli get-text
wezterm cli get-text --escapes
```

Observed documented behavior:

- captures textual content of a pane;
- `--escapes` includes color/style escape sequences;
- default region is the main screen, with options for line ranges.

This is useful for text/state inspection but is not a native pixel screenshot API.

## Kitty text capture

Kitty remote control provides:

```sh
kitten @ get-text
kitten @ get-text --ansi
kitten @ get-text --add-cursor
kitten @ get-text --add-wrap-markers
```

Documented behavior:

- `get-text` returns plain visible text by default;
- `--ansi` includes formatting escape sequences;
- `--add-cursor` appends ANSI escape codes describing cursor position/style;
- `--add-wrap-markers` inserts carriage returns at Kitty's visual wrap locations.

This gives reliable text-state artifacts even when pixel capture is not available.

## Rust CLI snapshot tools

Rust ecosystem tools include:

- `term-transcript`: captures CLI/REPL transcripts, can render SVGs, and supports snapshot-style testing.
- `rexpect`: scripts interactive CLI/REPL sessions through pseudo-terminals on Unix.
- `trycmd`: snapshot-tests command output.
- `insta`: general snapshot testing, often used underneath domain-specific tests.

`term-transcript` documentation explicitly notes limitations for complex cursor-moving terminal output: many non-SGR escape sequences are dropped, so it is not a full TUI renderer.

## Practical recommendation

Use two tiers when exact rendering matters:

1. Fast logical/text harness:
   - PTY + headless terminal emulator;
   - snapshot text/ANSI state.
2. Real-render harness:
   - actual target terminal emulator;
   - terminal-specific control API;
   - OS screenshot API for pixels.

The second tier is required for testing terminal graphics protocols, images, exact font rendering, and compositor interactions.
