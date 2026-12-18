#!/usr/bin/env bash
# Entry point for the plugin's MCP server (see ../.mcp.json).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/ensure-venv.sh"
cd "$ROOT/backend"
exec "$PY" -m app.mcp_server
