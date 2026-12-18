#!/usr/bin/env bash
# WBB Scout for coaches and staff: one command, no Claude Code and no Node.
#   start.sh [start|settings|load-data|stop]
# Everything personal lives OUTSIDE the app folder, in "$WBB_HOME" (default ~/Library/Application Support/WBB Scout
# on macOS, ~/.wbb-scout elsewhere): the database, your credentials (.env), logs, the Python environment.
# Replacing the app folder with a newer download therefore keeps your data.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -z "${WBB_HOME:-}" ]; then
  if [ "$(uname)" = "Darwin" ]; then WBB_HOME="$HOME/Library/Application Support/WBB Scout"; else WBB_HOME="$HOME/.wbb-scout"; fi
fi
export CLAUDE_PLUGIN_ROOT="$HERE" CLAUDE_PLUGIN_DATA="$WBB_HOME"
PORT="${WBB_PORT:-8765}"
URL="http://127.0.0.1:$PORT"
ENV_FILE="$WBB_HOME/.env"
export WBB_ENV_FILE="$ENV_FILE"   # where the app's Settings page saves your sign-ins
PIDFILE="$WBB_HOME/run/app.pid"

say() { printf '\n%s\n' "$*"; }
open_url() { [ -n "${WBB_NO_BROWSER:-}" ] && return 0; if command -v open >/dev/null 2>&1; then open "$1"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$1"; else echo "Open $1 in your browser."; fi; }
running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }

if [ ! -f "$HERE/frontend/dist/index.html" ]; then
  echo "This copy has no built web app (frontend/dist is missing)." >&2
  echo "Download the WBB Scout zip from the project's GitHub Releases page rather than the source code," >&2
  echo "or, if you are a developer, run: scripts/build-release.sh" >&2
  exit 1
fi

mkdir -p "$WBB_HOME/run" "$WBB_HOME/logs"
if [ ! -f "$ENV_FILE" ]; then  # your settings file, kept out of the app folder; WBB_DB_PATH comes from this script
  grep -v '^WBB_DB_PATH=' "$HERE/.env.example" > "$ENV_FILE"
  printf '\n# AI Assistant (optional)\nANTHROPIC_API_KEY=\n' >> "$ENV_FILE"
  chmod 600 "$ENV_FILE"
fi

settings() {
  if running; then
    say "Opening Settings in your browser. Sign in to Synergy there (once); it is tested and saved on this computer."
    open_url "$URL/settings"
  else
    say "Start WBB Scout first, then open Settings from the menu on the left (or run this again)."
  fi
}

case "${1:-start}" in
  settings) settings; exit 0 ;;
  stop)
    if running; then kill "$(cat "$PIDFILE")" && echo "WBB Scout stopped."; else echo "WBB Scout is not running."; fi
    rm -f "$PIDFILE"; exit 0 ;;
  restart)  # used by the in-app updater: stop the running copy, then fall through to a normal start
    if running; then kill "$(cat "$PIDFILE")" 2>/dev/null || true; sleep 2; fi
    rm -f "$PIDFILE" ;;
  start|load-data) ;;
  *) echo "usage: start.sh [start|settings|load-data|stop|restart]" >&2; exit 2 ;;
esac

# An admin copy can point at a database kept somewhere else (for example the one in a development checkout), so the
# installed app and the checkout show the same data: put WBB_DB_PATH=/full/path/wbb.duckdb in the settings file.
if grep -Eq '^WBB_DB_PATH=.+' "$ENV_FILE"; then
  WBB_DB_PATH="$(sed -n 's/^WBB_DB_PATH=//p' "$ENV_FILE" | tail -1)"; export WBB_DB_PATH
fi

say "Checking the Python environment (the first run takes 1-2 minutes)..."
source "$HERE/scripts/ensure-venv.sh"   # sets PY and WBB_DB_PATH (inside $WBB_HOME)
cd "$WBB_HOME"                          # the backend reads ./.env, i.e. your settings file
wbb() { PYTHONPATH="$HERE/backend" "$PY" -m app.cli "$@"; }

if [ "${1:-start}" = "load-data" ]; then
  if ! grep -Eq '^SYNERGY_CLIENT_ID=.+' "$ENV_FILE" || ! grep -Eq '^SYNERGY_CLIENT_SECRET=.+' "$ENV_FILE"; then
    say "You have not signed in to Synergy yet."
    settings
    echo "Sign in on the Settings page, then run this again."
    exit 1
  fi
  say "Loading your data: this season and last, with rosters, coaches, international, grassroots, high school and WNBA."
  echo "This takes 1-2 hours or more (Synergy slows down heavy use). It is safe to close this window or let the"
  echo "computer sleep: run this again and it continues where it stopped. The app works while it loads."
  wbb setup --quick --with "${WBB_CAPABILITIES:-all}"
  say "Done. Start WBB Scout to see your data (if it is already open, reload the page)."
  exit 0
fi

if running; then
  say "WBB Scout is already running: $URL"
  open_url "$URL"; exit 0
fi
if [ ! -f "$WBB_DB_PATH" ]; then
  say "First run: loading demo data (made-up players) so you can look around."
  wbb seed-demo >/dev/null
fi
say "Starting WBB Scout..."
# 127.0.0.1 only: the app has no logins, so it must not be reachable from other computers on the network
PYTHONPATH="$HERE/backend" nohup "$PY" -m uvicorn app.api.main:app --host 127.0.0.1 --port "$PORT" \
  >"$WBB_HOME/logs/app.log" 2>&1 &
echo $! > "$PIDFILE"
for _ in $(seq 1 60); do
  if curl -fsS "$URL/api/status" >/dev/null 2>&1; then
    say "WBB Scout is running: $URL"
    echo "It keeps running after you close this window. To stop it, double-click \"Stop WBB Scout\"."
    open_url "$URL"; exit 0
  fi
  running || break
  sleep 1
done
echo "WBB Scout did not start. Send this file to whoever supports the app: $WBB_HOME/logs/app.log" >&2
tail -5 "$WBB_HOME/logs/app.log" >&2 || true
exit 1
