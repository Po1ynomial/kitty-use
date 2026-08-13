# Slices

## Next

- [ ] Add repository URLs after the public Git remote exists

## Done

- [x] Prepare local v0.1.0 release metadata, license, notes, and compatibility wording
- [x] Restrict runtime artifacts to the current user
- [x] Add a destructive local release smoke script for the settled CLI workflow
- [x] Make startup failure-atomic and preserve schema-2 runtime identity for cleanup
- [x] Add focused lifecycle regression tests for legacy state and failed startup cleanup
- [x] Add opt-in doctor framebuffer capture check with signal-based image validation
- [x] Reduce runtime state and make doctor explicitly non-capturing
- [x] Validate placement-free hidden panel framebuffer capture
- [x] Document framebuffer screenshot contract and live-metadata runtime state
- [x] Replace macOS `screencapture` with Kitty framebuffer screenshots
- [x] Document `shell --no-wait` for persistent interactive commands
- [x] Add native-state `shell` command for shell prompt commands
- [x] Add `wait` command with explicit stable-is-not-done documentation
- [x] Make screenshot output path required and clean up positional argument handling
- [x] Remove public `--extent` passthrough from `get-text`/`get-ansi`
- [x] Refactor state/commands around Kitty's active OS window/tab/window focus model
- [x] Replace raw `debug-ls` with sanitized hierarchy-aware `status --verbose`
- [x] Record Kitty OS window/tab/window terminology
- [x] Print argparse help for bare `kitty-use`
- [x] Rewrite README as a user-facing CLI guide
- [x] Change `get-text`/`get-ansi` to stdout by default
- [x] Implement `start --visible` as a normal Kitty OS window backend
- [x] Split the single-file CLI into focused modules while preserving behavior
