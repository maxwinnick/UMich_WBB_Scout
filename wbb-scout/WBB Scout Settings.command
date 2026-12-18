#!/usr/bin/env bash
# Double-click in Finder (macOS). Opens the file where your Synergy credentials go.
cd "$(dirname "$0")" && exec scripts/start.sh settings
