#!/usr/bin/env bash
# Double-click in Finder (macOS). Downloads your program's data with your Synergy credentials (resumable).
cd "$(dirname "$0")" && exec scripts/start.sh load-data
