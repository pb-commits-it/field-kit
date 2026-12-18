#!/bin/sh
set -eu
kit=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
target=${1:-.}
root=$(git -C "$target" rev-parse --show-toplevel)
python3 "$kit/scripts/install_guardrails.py" "$kit" "$root"
