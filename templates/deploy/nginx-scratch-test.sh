#!/bin/sh
set -eu
exec python3 "$(dirname -- "$0")/nginx_scratch.py" "$@"
