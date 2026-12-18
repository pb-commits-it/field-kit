#!/bin/sh
# Supply the exact owner-selected license file to prepare.
set -eu
exec python3 "$(dirname "$0")/bootstrap_repo.py" "$@"
