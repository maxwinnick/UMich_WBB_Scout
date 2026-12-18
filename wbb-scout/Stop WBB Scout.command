#!/usr/bin/env bash
# Double-click in Finder (macOS). Stops the app.
cd "$(dirname "$0")" && exec scripts/start.sh stop
