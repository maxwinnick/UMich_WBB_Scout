#!/usr/bin/env bash
# Create or update the Python venv the plugin runs in: ${CLAUDE_PLUGIN_DATA}/venv (survives plugin updates).
# Rebuilt only when backend/pyproject.toml changes. Sourced by the other scripts; sets ROOT, DATA, PY.
# All output goes to stderr: stdout belongs to the MCP protocol when run-mcp.sh sources this.
set -euo pipefail
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
DATA="${CLAUDE_PLUGIN_DATA:-$ROOT/data}"
VENV="$DATA/venv"
mkdir -p "$DATA/logs"

find_python() {
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

# No Python 3.11+ on this computer: fetch a private copy with uv (https://docs.astral.sh/uv/). Both uv and that Python are
# kept inside $DATA; nothing is installed system-wide and no shell profile is changed.
bootstrap_python() {
  local uv="$DATA/uv/uv"
  if [ ! -x "$uv" ]; then
    command -v curl >/dev/null 2>&1 || return 1
    echo "wbb-scout: no Python 3.11+ found; downloading a private copy (one-time)..." >&2
    curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$DATA/uv" sh >&2 || return 1
  fi
  "$uv" python install 3.12 >&2 || return 1
  "$uv" python find 3.12
}

# one installer at a time (the MCP server and /wbb-dashboard can both get here first)
LOCK="$DATA/.venv.lock"
LOCK_WAIT_S="${WBB_VENV_LOCK_WAIT_S:-600}"
LOCK_HELD=0
release_lock() {  # only ever remove a lock this process owns
  if [ "$LOCK_HELD" = 1 ] && [ "$(cat "$LOCK/pid" 2>/dev/null)" = "$$" ]; then rm -rf "$LOCK"; fi
  LOCK_HELD=0
}
acquire_lock() {
  local waited=0 owner stale
  while :; do
    if mkdir "$LOCK" 2>/dev/null; then echo "$$" > "$LOCK/pid"; LOCK_HELD=1; return 0; fi
    owner="$(cat "$LOCK/pid" 2>/dev/null || true)"
    stale=0
    if [ -n "$owner" ]; then
      kill -0 "$owner" 2>/dev/null || stale=1                       # owner process is gone
    elif [ -n "$(find "$LOCK" -maxdepth 0 -mmin +20 2>/dev/null)" ]; then
      stale=1                                                       # no owner recorded and old (pre-pid lock, or a crash)
    fi
    if [ "$stale" = 1 ] && mv "$LOCK" "$LOCK.stale.$$" 2>/dev/null; then   # rename is atomic: one waiter wins
      if [ "$(cat "$LOCK.stale.$$/pid" 2>/dev/null || true)" = "$owner" ]; then
        rm -rf "$LOCK.stale.$$"
      else  # someone took a fresh lock between our check and the rename: give it back
        mv "$LOCK.stale.$$" "$LOCK" 2>/dev/null || rm -rf "$LOCK.stale.$$"
      fi
      continue
    fi
    if [ "$waited" -ge "$LOCK_WAIT_S" ]; then
      echo "wbb-scout: another wbb-scout process (pid ${owner:-unknown}) has been setting up the Python environment for over ${LOCK_WAIT_S}s." >&2
      echo "wbb-scout: wait for it to finish, or if nothing is running remove $LOCK and try again." >&2
      return 1
    fi
    sleep 1; waited=$((waited + 1))
  done
}
acquire_lock || exit 1
trap release_lock EXIT

HASH="$( (cat "$ROOT/backend/pyproject.toml"; echo v1) | shasum | cut -d' ' -f1)"
if [ ! -x "$VENV/bin/python" ] || [ "$(cat "$VENV/.pyproject-hash" 2>/dev/null)" != "$HASH" ]; then
  SYS_PY="$(find_python)" || SYS_PY="$(bootstrap_python)" || {
    echo "wbb-scout: Python 3.11+ is required and could not be downloaded automatically." >&2
    echo "wbb-scout: install it from https://www.python.org/downloads/ and start WBB Scout again." >&2; exit 1; }
  echo "wbb-scout: setting up Python environment in $VENV (one-time, ~1-2 min)..." >&2
  [ -x "$VENV/bin/python" ] || "$SYS_PY" -m venv "$VENV" >&2
  # dependencies only: the code itself runs from $ROOT/backend, so plugin updates need no reinstall
  "$VENV/bin/python" - "$ROOT/backend/pyproject.toml" > "$VENV/requirements.txt" <<'PYEOF'
import sys, tomllib
p = tomllib.load(open(sys.argv[1], "rb"))["project"]
print("\n".join(p["dependencies"] + p.get("optional-dependencies", {}).get("plugin", [])))
PYEOF
  "$VENV/bin/python" -m pip install -q --upgrade pip >&2
  "$VENV/bin/python" -m pip install -q -r "$VENV/requirements.txt" >&2
  echo "$HASH" > "$VENV/.pyproject-hash"
  echo "wbb-scout: Python environment ready." >&2
fi
release_lock
trap - EXIT
PY="$VENV/bin/python"
export WBB_DB_PATH="${WBB_DB_PATH:-$DATA/wbb.duckdb}"
