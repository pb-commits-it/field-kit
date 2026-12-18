#!/bin/sh
set -eu
exec python3 "$(dirname -- "$0")/github_controls.py" rulesets "$@"
