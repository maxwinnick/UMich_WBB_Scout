---
description: Refresh the local WBB Scout database with the latest Synergy + ESPN data (background, resumable).
argument-hint: "[current|quick]"
---

Refresh the user's WBB Scout data. Scope: "$ARGUMENTS" (default "current" = current season only; "quick" = current +
previous season).

1. Call `setup_status` from the `wbb-scout` MCP server. If a setup or refresh is already running, report its progress and stop.
2. Otherwise call `setup_database` with `scope` set to the chosen scope and `restart` = true for the current-season steps
   to be re-pulled. Report that it runs in the background, that Synergy may throttle (15–60 s/request), and that the app
   picks up new data within 10 minutes of each step finishing.
3. Suggest checking progress later with `/wbb-scout:wbb-setup` or by asking "how is the refresh going?" (→ `setup_status`).
