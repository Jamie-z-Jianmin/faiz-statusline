#!/usr/bin/env bash
# Installer for Faiz StatusLine (`faiz-statusline`) — A-Strict zero-dependency Antigravity CLI statusLine.
# Sunset When: Antigravity CLI (`agy`) natively ships built-in split-pane quota & pace matrices.
set -euo pipefail

SCRIPT_PATH="${BASH_SOURCE[0]:-}"
REPO_DIR=""
if [ -n "$SCRIPT_PATH" ] && [ -f "$SCRIPT_PATH" ]; then
    REPO_DIR="$(cd -P "$(dirname "$SCRIPT_PATH")" && pwd)"
fi
WIRE_SETTINGS=0
SETTINGS_PATH_ARG=""
REPO_URL="${FAIZ_STATUSLINE_REPO_URL:-https://github.com/Jamie-z-Jianmin/faiz-statusline.git}"

usage() {
    cat <<'EOF'
Usage: ./install.sh [--wire-settings] [--settings-path <path>] [--help]

Installs:
  1. Managed Python 3.12 symlink at ~/.local/share/faiz-statusline/python3 (bypasses macOS xcrun stub)
  2. Fast-path `-S` launcher at ~/.local/bin/faiz-statusline + precompiled `.pyc` bytecode
  3. Optional `--wire-settings` safe backup & migration of ~/.gemini/antigravity-cli/settings.json
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --wire-settings)
            WIRE_SETTINGS=1
            shift
            ;;
        --settings-path)
            [ $# -ge 2 ] || { echo "--settings-path requires a path" >&2; exit 1; }
            SETTINGS_PATH_ARG="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

_pick_python312() {
    local cand
    # 1. Prefer uv minor-version or managed 3.12 binary (avoids /usr/bin/python3 xcrun stub)
    if command -v uv >/dev/null 2>&1; then
        cand="$(uv python find 3.12 2>/dev/null || true)"
        if [ -n "$cand" ] && [ -x "$cand" ] && [ "$cand" != "/usr/bin/python3" ]; then
            echo "$cand"
            return 0
        fi
    fi
    # 2. Check common uv / Homebrew / pyenv stable 3.12 binaries
    for cand in \
        "$HOME/.local/bin/python3.12" \
        /opt/homebrew/opt/python@3.12/bin/python3.12 \
        /usr/local/opt/python@3.12/bin/python3.12 \
        /opt/homebrew/bin/python3.12 \
        /usr/local/bin/python3.12 \
        "$(command -v python3.12 2>/dev/null || true)"; do
        if [ -n "$cand" ] && [ -x "$cand" ] && [ "$cand" != "/usr/bin/python3" ]; then
            echo "$cand"
            return 0
        fi
    done
    # 3. Search ~/.local/share/uv/python for any 3.12 binary
    if [ -d "$HOME/.local/share/uv/python" ]; then
        cand="$(find "$HOME/.local/share/uv/python" -maxdepth 3 -path '*/cpython-3.12*/bin/python3.12' -type f 2>/dev/null | sort -V | tail -n 1 || true)"
        if [ -n "$cand" ] && [ -x "$cand" ]; then
            echo "$cand"
            return 0
        fi
    fi
    # 4. Fallback to python3 if >= 3.12
    cand="$(command -v python3 2>/dev/null || true)"
    if [ -n "$cand" ] && "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; then
        "$cand" -c 'import os, sys; print(os.path.realpath(sys.executable))'
        return 0
    fi
    echo "ERROR: Python >= 3.12 is required (install via `uv python install 3.12` or Homebrew)." >&2
    return 1
}

_wire_agy_settings() {
    local target="${SETTINGS_PATH_ARG:-${FAIZ_SETTINGS_PATH:-$HOME/.gemini/antigravity-cli/settings.json}}"
    local py_bin="$1"
    local entry_cmd="$HOME/.local/bin/faiz-statusline"
    "$py_bin" - "$target" "$entry_cmd" <<'PYEOF'
import json, os, shutil, sys, time
from pathlib import Path

target = Path(sys.argv[1]).expanduser()
entry_cmd = sys.argv[2]
target.parent.mkdir(parents=True, exist_ok=True)
if not target.exists():
    data = {"statusLine": {"type": "command", "command": entry_cmd, "enabled": True}}
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wired statusLine (new file): {target}")
    sys.exit(0)

try:
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("root is not a JSON object")
except Exception as exc:
    print(f"ERROR: Refusing to edit invalid JSON {target}: {exc}", file=sys.stderr)
    sys.exit(1)

sl = raw.get("statusLine") if isinstance(raw.get("statusLine"), dict) else {}
if sl.get("type") == "command" and sl.get("command") == entry_cmd and sl.get("enabled", True) is not False:
    print(f"Already wired: {target}")
    sys.exit(0)

bak = f"{target}.bak.{time.strftime('%Y%m%d%H%M%S')}"
shutil.copy2(target, bak)
sl = dict(sl)
sl["type"] = "command"
sl["command"] = entry_cmd
sl["enabled"] = True
raw["statusLine"] = sl
tmp = f"{target}.tmp.{os.getpid()}"
Path(tmp).write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
os.replace(tmp, target)
print(f"Wired statusLine (backup: {bak}): {target}")
PYEOF
}

PY312="$(_pick_python312)"
SHARE_DIR="$HOME/.local/share/faiz-statusline"
MANAGED_PY="$SHARE_DIR/python3"
BIN_DIR="$HOME/.local/bin"
ENTRY_OUT="$BIN_DIR/faiz-statusline"

mkdir -p "$SHARE_DIR" "$BIN_DIR"
if [ -z "$REPO_DIR" ] || [ ! -d "$REPO_DIR/src/faiz_statusline" ]; then
    REPO_DIR="$SHARE_DIR/repo"
    if [ -d "$REPO_DIR/.git" ]; then
        git -C "$REPO_DIR" pull --ff-only >/dev/null
    else
        git clone --depth 1 "$REPO_URL" "$REPO_DIR" >/dev/null
    fi
fi
SRC_DIR="$REPO_DIR/src"
ln -sf "$PY312" "$MANAGED_PY"

# Precompile .pyc bytecode for fastest -S startup
"$MANAGED_PY" -m compileall -q "$SRC_DIR/faiz_statusline" 2>/dev/null || true

# Generate fast-path `-S` launcher (not committed to Git; repo bin/ stays portable)
PY_SRC_LITERAL="$("$MANAGED_PY" -c 'import json, sys; print(json.dumps(sys.argv[1]))' "$SRC_DIR")"
TMP_BIN="$ENTRY_OUT.tmp.$$"
cat > "$TMP_BIN" <<EOF
#!${MANAGED_PY} -S
"""Installed A-Strict fast-path launcher for faiz-statusline (generated by install.sh)."""
import os
import sys

_SRC = ${PY_SRC_LITERAL}
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

if len(sys.argv) == 1:
    from faiz_statusline.render import run_stdin_statusline

    run_stdin_statusline(entry_bin=__file__)
else:
    from faiz_statusline.__main__ import main

    sys.exit(main())
EOF
chmod +x "$TMP_BIN" "$REPO_DIR/bin/faiz-statusline"
mv -f "$TMP_BIN" "$ENTRY_OUT"

echo "Installed managed python: $MANAGED_PY -> $PY312"
echo "Installed launcher:       $ENTRY_OUT"

if [ "$WIRE_SETTINGS" -eq 1 ]; then
    _wire_agy_settings "$MANAGED_PY"
fi
