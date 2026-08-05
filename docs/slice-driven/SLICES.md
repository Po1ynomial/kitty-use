# Slices

## Next

- [ ] Validate placement-free hidden panel framebuffer capture
- [ ] Add a lightweight smoke script for the settled CLI workflow
- [ ] Add focused tests for send-script parsing and state validation

## Done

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
- [x] Rename doctor skip flag to skip all active permission checks
- [x] Rewrite README as a user-facing CLI guide
- [x] Change `get-text`/`get-ansi` to stdout by default
- [x] Add Accessibility permission check to `doctor`
- [x] Implement `start --visible` as a normal Kitty OS window backend
- [x] Split the single-file CLI into focused modules while preserving behavior
