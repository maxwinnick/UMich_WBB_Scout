---
name: wbb-setup
description: Set up WBB Scout — check prerequisites and credentials, then build the local Synergy + ESPN database in the background and report progress.
argument-hint: "[quick|full|current]"
disable-model-invocation: true
---

# WBB Scout setup

Goal: the user ends with a populated local database and knows how to use it. The database lives in the plugin's data
folder and is built from **their own** Synergy credentials; licensed data is never shared.

Scope from the arguments: `$ARGUMENTS` (default `quick`).
- `quick`: current + previous season (~1–2 hours when Synergy is responsive).
- `full`: every season since 2019-20 (several hours; best overnight).
- `current`: just the current season.

Steps:
1. **Prerequisites.** Run `python3 --version` and `node --version`. Python 3.11+ is required; Node 20+ only for the web
   app. If missing, tell the user how to install them (macOS: `brew install python@3.12 node`) and stop.
2. **MCP server.** Call the `setup_status` tool from the `wbb-scout` MCP server. If the server isn't connected yet, its
   first start is building a Python environment (1–2 min): ask the user to wait, then run `/mcp` and reconnect `wbb-scout`.
3. **Credentials.** If `setup_database` reports missing Synergy credentials, tell the user to run
   `/plugin` → Installed → wbb-scout → Configure (or `claude plugin configure wbb-scout@wbb-gm`), enter the Synergy client id
   and secret, and restart Claude Code. Never ask them to paste secrets into the chat.
4. **Start the build:** call `setup_database` with the chosen scope. It runs in the background and is resumable — if it
   stops (laptop sleep, Synergy throttling), running this again skips finished steps.
   By default it builds core scouting plus possession detail. The Official Rosters, Coaching Universe, Programs,
   War Room and International pages need more: ask which the user wants and pass `capabilities`, e.g.
   `"core,events,rosters"` or `"all"` (`rosters` = official rosters + coaches, `pathways` = grassroots circuits, high school and WNBA from Synergy, `intl` =
   international; `"core"` alone skips the large possession download). Capabilities can be added later the same way.
   A step that finishes without storing any rows is reported as failed, not done.
5. **Report:** call `setup_status` and summarize which steps are done. Explain that Synergy slows to 15–60 s per request
   under heavy use, so a step that seems stuck is usually throttled, not broken.
6. **Next steps:** while it runs or after, the user can ask questions directly (e.g. "Who were the biggest steals of the
   2021 class?") or open the web app with `/wbb-scout:wbb-dashboard`. The AI Assistant tab in the app needs the optional
   Anthropic API key in the plugin settings.
