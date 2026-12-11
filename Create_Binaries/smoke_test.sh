#!/bin/bash
# Start OpenTab with --smoke-test and fail unless it opened its window.
# Usage: Create_Binaries/smoke_test.sh path/to/opentab   (uses xvfb-run on Linux CI)
set -u
EXE="$1"
LOG="$HOME/.opentab/opentab.log"
rm -f "$LOG"
if [[ "$(uname)" == "Linux" && -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  xvfb-run -a "$EXE" --smoke-test; code=$?
else
  "$EXE" --smoke-test; code=$?
fi
text="$(cat "$LOG" 2>/dev/null || echo '(no log written)')"
echo "$text"
one="${text//$'\n'/%0A}"
if [[ $code == 0 && "$text" == *"smoke test passed"* ]]; then
  echo "::notice title=OpenTab started on $(uname)::$one"
else
  echo "::error title=OpenTab did not start on $(uname) (exit $code)::$one"
  exit 1
fi
