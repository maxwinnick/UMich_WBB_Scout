# Installing WBB Scout as a Claude Code plugin

WBB Scout ships as a Claude Code plugin from a private GitHub repo. Each person who installs it builds **their own**
local database from **their own** Synergy API credentials. Licensed Synergy data is never redistributed: the repo
contains code only, and the database lives in your plugin data folder
(`~/.claude/plugins/data/wbb-scout-wbb-gm/wbb.duckdb`).

What you get:
- **Ask Claude** (in Claude Code) about players, teams, recruits, the transfer portal and pipelines. An MCP server gives
  Claude ~28 tools over your database, and every answer links back to the web app.
- **The web app** (`/wbb-scout:wbb-dashboard`): the WBB Scout pages, plus an **AI Assistant** tab with a model picker.
- **Setup and refresh commands** that build and update the database in the background, and can resume after interruptions.

## 1. Prerequisites

| Need | Why | Check |
|---|---|---|
| Claude Code | runs the plugin | `claude --version` |
| Python 3.11+ | MCP server, data pipeline, API | `python3 --version` (macOS: `brew install python@3.12`) |
| Node.js 20+ | the web app only | `node --version` (macOS: `brew install node`) |
| Git access to the private repo | to install and update the plugin | see below |
| Synergy External API client id + secret | to build the database | from your program's Synergy account |
| Anthropic API key (optional) | only for the web app's AI Assistant tab | console.anthropic.com |

**Git access.** Claude Code clones the repo with your existing git credentials and never prompts for them. Use one of:
- SSH: a key added to GitHub, with no passphrase prompt (use `ssh-add`) and `github.com` in `known_hosts`. Test it with
  `ssh -T git@github.com`.
- HTTPS: run `gh auth login`, then `gh auth setup-git`. Set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` to make Claude Code use
  HTTPS.

The repo owner must give you read access to the repo.

## 2. Install

```bash
claude plugin marketplace add <owner>/WBB_GM
```

```bash
claude plugin install wbb-scout@wbb-gm
```

Then start `claude` and enter your keys. The shell `install` command doesn't prompt for them, so open
`/plugin` → **Installed** → **wbb-scout** → **Configure**. You can also install from inside Claude Code with
`/plugin install wbb-scout@wbb-gm`, which prompts for the keys directly. Sensitive values are stored in secure storage,
not in settings files.

- `synergy_client_id`, `synergy_client_secret` (required)
- `anthropic_api_key` (optional; only for the AI Assistant tab)
- `assistant_model` (default `claude-opus-5-5`; you can also switch in the app)

Restart Claude Code after changing keys.

The first time the MCP server starts, it builds a Python environment in the plugin data folder. This takes about
30 seconds to 2 minutes. If `/mcp` shows `wbb-scout` as failed on that first start, wait a minute and reconnect it from
`/mcp`.

## 3. Build your database

In Claude Code:

```
/wbb-scout:wbb-setup            # quick: current + previous season (~1–2 h)
/wbb-scout:wbb-setup full       # every season since 2019-20 (several hours, best overnight)
```

Setup runs in the background. Ask "how is setup going?" to see progress (the `setup_status` tool). It is resumable: if it
stops (laptop sleep, network, Synergy throttling), run the same command again and finished steps are skipped.
Synergy slows to 15–60 s per request under heavy use, so a step that looks stuck is usually throttled, not broken.

## 4. Use it

- Ask in Claude Code: *"Who were the biggest steals of the 2021 class?"*, *"Compare South Carolina and UCLA this
  season"*, *"Which portal players fit Iowa's needs?"*, *"Where does Iowa get its players?"*
- `/wbb-scout:wbb-dashboard` starts the web app at <http://localhost:5173> (API on :8765). Stop it with
  `/wbb-scout:wbb-dashboard stop`. The first page load takes about a minute while caches build.
- `/wbb-scout:wbb-refresh` pulls the latest data for the current season (`quick` refreshes the current and previous
  seasons).
- `/wbb-scout:wbb-demo` walks through the demo script using live answers from your data.

## 5. Updating

```bash
claude plugin marketplace update wbb-gm
```

```bash
claude plugin update wbb-scout@wbb-gm
```

Your database and Python environment are kept. The environment is rebuilt automatically when dependencies change.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `marketplace add` fails to clone | Check that you have repo access. Run `ssh -T git@github.com`, or `gh auth status` followed by `gh auth setup-git`. |
| `wbb-scout` MCP server failed | The first start may still be building the environment. Wait, then reconnect from `/mcp`. Check `python3 --version` (3.11+ needed). |
| "Synergy credentials are missing" | Enter them under `/plugin` → Installed → wbb-scout → Configure, then restart Claude Code. |
| Tools say "no data yet" | Run `/wbb-scout:wbb-setup`, then ask for its status. |
| A setup step failed | Re-run `/wbb-scout:wbb-setup` to resume. Logs are in `~/.claude/plugins/data/wbb-scout-wbb-gm/logs/`. |
| "database is busy" | An ingest is writing. DuckDB allows one writer, so try again in a minute. |
| Dashboard won't start | Install Node 20+. Check `logs/api.log` and `logs/ui.log` in the data folder. If ports 8765 or 5173 are taken, set `WBB_API_PORT` / `WBB_UI_PORT`. |
| AI Assistant says no API key | Add `anthropic_api_key` in the plugin settings, restart Claude Code, then restart the dashboard. |

To uninstall, run `claude plugin uninstall wbb-scout@wbb-gm`. This deletes the data folder, including your database,
unless you add `--keep-data`.

## Developing locally

```bash
claude plugin validate ./wbb-scout
```

```bash
claude --plugin-dir ./wbb-scout
```

`--plugin-dir` loads the plugin for one session without installing it, and `/reload-plugins` picks up edits. The MCP
server can also run directly: `cd wbb-scout/backend && .venv/bin/python -m app.mcp_server`. In a dev checkout, the
`.env` file supplies keys and `WBB_DB_PATH`.
