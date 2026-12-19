#!/usr/bin/env bash
# Fast (<5s), 100% offline deterministic verification smoke script for faiz-statusline.
# Sunset When: Antigravity CLI natively supersedes faiz-statusline.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

cmp -s install.sh docs/site/install.sh
bash -n install.sh

PY_BIN="$HOME/.local/share/faiz-statusline/python3"
if [ ! -x "$PY_BIN" ]; then
    PY_BIN="$(command -v python3)"
fi

PYTHONPATH="$REPO_ROOT/src" "$PY_BIN" -m unittest discover -s tests -q
echo "SMOKE_OK: faiz-statusline"
