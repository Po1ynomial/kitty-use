#!/bin/sh
set -eu

# This check replaces and stops the normally managed kitty-use runtime.
# Do not run it while you need an existing kitty-use session.

CLI=${KITTY_USE_CLI:-kitty-use}
ARTIFACTS=${KITTY_USE_SMOKE_ARTIFACTS:-/tmp/kitty-use-release-smoke}
TEXT="$ARTIFACTS/screen.txt"
PNG="$ARTIFACTS/screen.png"
MARKER=kitty-use-release-smoke-ok

cleanup() {
	"$CLI" stop >/dev/null 2>&1 || true
}
trap cleanup EXIT HUP INT TERM

rm -rf "$ARTIFACTS"
mkdir -p "$ARTIFACTS"

"$CLI" doctor --capture
"$CLI" start --restart --isolated --cols 60 --rows 12
"$CLI" shell "printf '$MARKER\\n'"
"$CLI" wait text "$MARKER" --timeout 10
"$CLI" get-text -o "$TEXT"
"$CLI" screenshot "$PNG"

grep -F "$MARKER" "$TEXT" >/dev/null
test -s "$PNG"

"$CLI" stop
trap - EXIT HUP INT TERM

printf 'Release smoke passed. Artifacts: %s\n' "$ARTIFACTS"
