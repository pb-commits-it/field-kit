#!/bin/sh
set -eu
if [ "${GITHUB_ACTIONS:-}" = true ]; then
  echo FAIL
  exit 1
fi
exec python3 "$(dirname -- "$0")/github_controls.py" review "$@"
