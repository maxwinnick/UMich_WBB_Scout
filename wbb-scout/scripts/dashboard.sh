#!/usr/bin/env bash
# Start / stop the WBB Scout web app (FastAPI + Vite) in the background.
#   dashboard.sh [start|stop|status]
# Ports: WBB_API_PORT (default 8765), WBB_UI_PORT (default 5173). Logs: ${CLAUDE_PLUGIN_DATA}/logs/{api,ui}.log
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/ensure-venv.sh"
API_PORT="${WBB_API_PORT:-8765}"
UI_PORT="${WBB_UI_PORT:-5173}"
RUN="$DATA/run"
mkdir -p "$RUN"

alive() { [ -f "$RUN/$1.pid" ] && kill -0 "$(cat "$RUN/$1.pid")" 2>/dev/null; }

stop() {
  for s in ui api; do
    if alive "$s"; then
      pid="$(cat "$RUN/$s.pid")"
      pkill -P "$pid" 2>/dev/null || true
      kill "$pid" 2>/dev/null || true
      echo "stopped $s (pid $pid)"
    fi
    rm -f "$RUN/$s.pid"
  done
}

case "${1:-start}" in
  stop) stop; exit 0 ;;
  status)
    for s in api ui; do alive "$s" && echo "$s: running (pid $(cat "$RUN/$s.pid"))" || echo "$s: stopped"; done
    exit 0 ;;
  start) ;;
  *) echo "usage: dashboard.sh [start|stop|status]" >&2; exit 2 ;;
esac

command -v npx >/dev/null 2>&1 || { echo "Node.js 20+ is required for the web app (https://nodejs.org or 'brew install node')." >&2; exit 1; }
FE="$ROOT/frontend"
LOCK_HASH="$(shasum "$FE/package-lock.json" | cut -d' ' -f1)"
if [ ! -d "$FE/node_modules" ] || [ "$(cat "$FE/node_modules/.lock-hash" 2>/dev/null)" != "$LOCK_HASH" ]; then
  echo "Installing web app dependencies (one-time)..."
  (cd "$FE" && npm ci --no-audit --no-fund --loglevel=error) >"$DATA/logs/npm.log" 2>&1 || { echo "npm ci failed; see $DATA/logs/npm.log" >&2; exit 1; }
  echo "$LOCK_HASH" > "$FE/node_modules/.lock-hash"
fi

if ! alive api; then
  (cd "$ROOT/backend" && nohup "$PY" -m uvicorn app.api.main:app --port "$API_PORT" >"$DATA/logs/api.log" 2>&1 & echo $! >"$RUN/api.pid")
fi
if ! alive ui; then
  (cd "$FE" && API_PORT="$API_PORT" nohup npx vite --port "$UI_PORT" --strictPort >"$DATA/logs/ui.log" 2>&1 & echo $! >"$RUN/ui.pid")
fi

for _ in $(seq 1 60); do
  if curl -fsS "http://localhost:$API_PORT/openapi.json" >/dev/null 2>&1 && curl -fsS "http://localhost:$UI_PORT" >/dev/null 2>&1; then
    echo "WBB Scout is running: http://localhost:$UI_PORT  (API on :$API_PORT; the first page load can take ~1 min while caches build)"
    echo "Stop it with: /wbb-dashboard stop"
    exit 0
  fi
  sleep 1
done
echo "Started, but not answering yet. Check $DATA/logs/api.log and $DATA/logs/ui.log" >&2
exit 1
