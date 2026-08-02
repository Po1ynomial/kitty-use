# Kitty remote shell control primitives

## Scope

Facts from Kitty 0.48.1 documentation/source inspection and local remote-control observations about detecting terminal state, shell idleness, and command completion from outside a Kitty window.

These facts are useful for tools that drive a Kitty instance through `kitten @ --to SOCKET ...` and need to decide whether it is safe to send shell input, wait for a command to finish, or distinguish shell prompts from full-screen TUIs.

## Kitty state channels

Kitty exposes shell/terminal state through several channels:

| Channel | Mechanism | Shell integration required? | Notes |
| --- | --- | ---: | --- |
| Remote control | `kitten @ ls`, `kitten @ get-text` | Mixed | Easiest channel for an external controller using a Kitty socket. |
| Terminal mode query | DECRQM escape sequences such as `CSI ? 1049 $ p` | No | Useful inside the PTY for terminal mode checks such as alternate screen. |
| Shell integration protocol | OSC 133 prompt/command markers | Yes | Native source of prompt and command start/end information. |

## Alternative screen detection

Full-screen TUIs such as Vim, Less, Top, Fzf, and many terminal UIs usually switch Kitty into the alternate screen.

`kitten @ ls` reports this per Kitty window:

```json
{
  "in_alternate_screen": false
}
```

Important facts:

- `in_alternate_screen` does **not** require shell integration.
- `false` means the main screen is active.
- `true` means the alternate screen is active.
- A remote controller should generally refuse to send shell commands when `in_alternate_screen` is true, unless the user explicitly requests raw/forced input.

The other screen buffer can be inspected through `get-text`:

```sh
kitten @ get-text --extent alternate
kitten @ get-text --extent alternate_scrollback
```

Terminal programs can also query alternate-screen mode with DECRQM:

```text
CSI ? 1049 $ p
```

Kitty replies with mode state, for example:

```text
CSI ? 1049;1 $ y  # mode set: alternate screen active
CSI ? 1049;2 $ y  # mode reset: main screen active
CSI ? 1049;0 $ y  # mode unknown/unsupported
```

Mode `1049` is the common xterm alternate-screen mode that saves cursor state and clears the alternate screen on entry. Older related modes include `47` and `1047`.

## Shell idleness detection

`kitten @ ls` exposes two useful per-window fields:

```json
{
  "at_prompt": true,
  "foreground_processes": [
    {"pid": 8421, "cmdline": ["bash"], "cwd": "/home/user/project"}
  ]
}
```

### `at_prompt`

`at_prompt` is Kitty's shell-integration-aware prompt-state signal.

Important facts:

- It requires shell integration prompt markers.
- It is false when the cursor is invisible or the alternate screen is active.
- It uses OSC 133 prompt/output markers to determine whether the cursor is at a shell prompt.
- It is the strongest remote-control signal that the shell is awaiting input when shell integration is available.

Practical policy:

- Treat `at_prompt: true` plus `in_alternate_screen: false` as a strong indication that shell input is safe.
- Treat `at_prompt: false` as not safe for shell commands unless the user explicitly forces input.
- If `at_prompt` is missing or unreliable, fall back to foreground process checks.

### `foreground_processes`

`foreground_processes` reports the process group currently attached to the Kitty window's PTY.

Important facts:

- It does **not** require shell integration.
- When an interactive shell is idle, the foreground process group is typically the shell process.
- When a command is running, the foreground process group usually contains the command's process or processes.
- This makes it a useful fallback for detecting shell idleness when shell integration is unavailable.

Practical policy:

- If `foreground_processes` contains only a known shell such as `sh`, `bash`, `zsh`, `fish`, `ksh`, or `tcsh`, the window is likely idle at a shell.
- If it contains a non-shell foreground command, a pipeline, a TUI, or no recognizable command, a controller should not assume the shell is ready.
- Foreground-process idleness can detect that a command returned to the shell, but it may not provide an exit status.

## Command completion and exit status

With shell integration, Kitty records command completion state in `kitten @ ls`:

```json
{
  "last_cmd_exit_status": 0,
  "last_reported_cmdline": "git status"
}
```

Important facts:

- `last_cmd_exit_status` comes from shell integration command-end markers.
- `last_reported_cmdline` identifies the last command reported by shell integration.
- These fields are useful for implementing a native Kitty shell-command runner without injecting sentinel strings into the terminal.

A polling controller can run a command and wait for:

1. `foreground_processes` or `at_prompt` to indicate the shell became busy, then
2. `foreground_processes` to return to a shell-only group and/or `at_prompt` to become true, then
3. `last_cmd_exit_status` to provide the command result when available.

## Command output regions

Kitty can return shell-integration-marked command output regions:

```sh
kitten @ get-text --extent last_cmd_output
kitten @ get-text --extent last_cmd_output --ansi
kitten @ get-text --extent last_non_empty_output
kitten @ get-text --extent first_cmd_output_on_screen
kitten @ get-text --extent last_visited_cmd_output
```

Important facts:

- These extents require shell integration.
- `last_cmd_output` returns the output region for the last command.
- `last_non_empty_output` skips commands that produced no output.
- These modes are better suited to a command-output capture feature than to a general visible-screen snapshot.

## Watchers and raw shell integration

Kitty also has lower-level mechanisms that can be useful for future work:

- Command start/stop watchers can receive push-style events when shell integration reports command boundaries.
- Raw OSC 133 shell integration markers are emitted in the PTY stream:

  ```text
  OSC 133;A        # prompt drawn; shell ready
  OSC 133;C        # command about to execute
  OSC 133;D;<code> # command finished with exit code
  ```

These mechanisms are more invasive than polling `kitten @ ls`, but they can reduce latency and ambiguity for advanced command-running features.

## Practical controller policy

A conservative remote shell controller can use this policy:

1. Read the current Kitty OS window/tab/window through `kitten @ ls`.
2. Refuse shell commands when `in_alternate_screen` is true, unless forced.
3. Refuse shell commands when foreground processes do not look like an idle shell, unless forced.
4. Prefer `at_prompt` when shell integration is available.
5. After sending a shell command, wait for Kitty to report the shell idle again.
6. Use `last_cmd_exit_status` when available.
7. If shell integration is unavailable, use foreground-process idleness as a fallback and treat exit status as unknown.

This avoids injecting sentinel text into the user's terminal while still giving a useful completion signal for ordinary shell commands.

## Caveats

- These facts were checked against Kitty 0.48.1.
- Shell prompt state and command output regions depend on Kitty shell integration.
- Foreground process checks are useful but heuristic: shells, wrappers, job-control behavior, nested shells, and multiplexers can complicate interpretation.
- Persistent commands such as Vim, Glow, Less, REPLs, servers, and file watchers intentionally do not return to an idle shell promptly. Controllers should send them with a no-wait/interactive mode and then use raw key input, screenshots, and text snapshots for inspection.

## Relevant Kitty source areas

Source files/areas useful for re-checking these facts when Kitty changes:

| Area | Relevance |
| --- | --- |
| `kitty/window.py` | Window JSON shape for `kitten @ ls`, command end handling, command output markers. |
| `kitty/child.py` | Foreground process group reporting. |
| `kitty/screen.c` | Prompt detection, alternate-screen mode state, mode status reporting, OSC 133 parsing. |
| `kitty/rc/get_text.py` | `kitten @ get-text` extents. |
| `kitty/rc/ls.py` | `kitten @ ls` remote-control command. |
| `docs/shell-integration.rst` | Kitty shell integration protocol documentation. |
