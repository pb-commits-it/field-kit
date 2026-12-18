#!/bin/sh
# TODO: Paul must choose a license before prepare; no LICENSE is supplied.
set -eu
exec python3 "$(dirname "$0")/bootstrap_repo.py" "$@"
