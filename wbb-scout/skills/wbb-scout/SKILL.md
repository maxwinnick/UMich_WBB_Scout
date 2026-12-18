---
name: wbb-scout
description: Answer questions about NCAA D1 women's college basketball — players, teams, high-school recruits, ESPN rankings vs college outcomes, the transfer portal, team style and needs, AAU programs and where talent comes from — using the WBB Scout MCP tools over the user's local Synergy + ESPN database.
when_to_use: The user asks about a women's college basketball player, team, recruit, recruiting class, transfer, portal fit, conference, AAU program or geography, or about WBB Scout metrics (CIS, value over rank, tiers, needs, comps).
---

# Answering with WBB Scout

The `wbb-scout` MCP server reads the user's local database (built by `/wbb-scout:wbb-setup`). Its tools return compact
markdown with links into the local web app (`http://localhost:5173/...`).

## Workflow
1. **Find ids first.** Players: `search_players` (name fragment). Teams: `list_teams` with `query`. Recruits without college
   data: `find_recruits` with `query`.
2. **Then the detail tool:**
   - Player: `get_player` (seasons, recruiting, transfers, play types, shot making, defense), `get_player_court`, `get_player_comps`.
   - Team: `get_team` (ratings, style, roster status, needs, incoming), `get_team_court` (four factors, lineups, on/off),
     `get_team_pipeline` (origins, development), `get_portal_fits` (portal players for its needs).
   - Recruiting: `overview_findings` (headline findings, steals/misses), `find_recruits`, `star_sources`,
     `players_outside_espn_top100`, `grade_vs_rank`.
   - Portal: `transfers` (how moves translated). Geography: `geo_summary`, `area_detail`, `aau_programs`.
   - Definitions: `explain_metric`. Anything else: `describe_schema`, then `run_sql` (read-only; always filter `syn_events`).
3. Call independent tools in parallel.

## How to answer
- Lead with the answer, then the numbers that support it, each with its season. Use a compact table for comparisons.
- **Keep the tools' markdown links** for players and teams so the user can click through.
- Seasons are spring years: 2026 = 2025-26.
- Say plainly when data is missing, a player is unlinked, a sample is small, or a number is a heuristic. Key caveats:
  ESPN ranks for 2023+ classes are derived from grade (everyone outside the top 100 shows as 101); 2024-25 classes have
  too few college seasons to judge; CIS weights are uncalibrated and likely under-credit low-usage defensive bigs; needs
  and fit scores are rule-based; comps are similarity, not forecasts; On3/247/NIL data isn't included.
- Don't invent numbers. If a tool errors with "no data", suggest `/wbb-scout:wbb-setup` (or `/wbb-scout:wbb-refresh`).
- Only call `label_player`, `refresh_data` or `setup_database` when the user explicitly asks for that action.

For a visual page, offer `/wbb-scout:wbb-dashboard` (local web app with charts and an AI Assistant tab).
