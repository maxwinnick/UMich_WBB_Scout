"""MCP server (stdio) exposing every app/tools tool, plus reference resources, to Claude Code / Claude Desktop.

    python -m app.mcp_server

Tools return markdown text (the Claude Code CLI doesn't render MCP Apps). `show_card` additionally points at a
ui:// HTML resource that MCP Apps hosts (claude.ai, Claude Desktop) render as a card.
"""

from __future__ import annotations

import functools
import html
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from app import knowledge
from app.tools import Tool, load_all

INSTRUCTIONS = f"""WBB Scout: women's college basketball (NCAA D1) analytics over the user's local Synergy + ESPN database.
Use the tools to look up players, teams, recruits, transfers and geography; cite the numbers they return and keep the
markdown links (they open the local web app). Seasons are spring years (2026 = 2025-26). If a tool says data is missing,
say so rather than guessing. Use run_sql (after describe_schema) only when no other tool answers the question.

{knowledge.CAVEATS}"""

CARD_URI = "ui://wbb/card.html"
BACKEND = Path(__file__).resolve().parents[1]
SCRIPTS = BACKEND.parent / "scripts"
RUN_DIR = Path(os.environ.get("CLAUDE_PLUGIN_DATA") or BACKEND.parent / "data") / "run"


def _as_text(result: Any) -> str:
    return result if isinstance(result, str) else json.dumps(result, default=str, indent=1)


NO_DATA = ("The local WBB Scout database has no data yet (or is still being built). Run /wbb-scout:wbb-setup to build it, "
           "or check progress with the setup_status tool.")


def _explain(e: Exception) -> str:
    msg = str(e)
    if "does not exist" in msg or isinstance(e, (IndexError, KeyError)) and not _has_data():
        return NO_DATA
    if "lock" in msg.lower():
        return "The database is busy (an ingest is writing to it). Try again in a minute."
    return f"{type(e).__name__}: {msg}"


def _has_data() -> bool:
    from app.db import query_df

    try:
        return bool(query_df("SELECT count(*) AS n FROM syn_player_seasons")["n"].iloc[0])
    except Exception:  # noqa: BLE001
        return False


def _register(server: MCPServer, t: Tool) -> None:
    @functools.wraps(t.fn)
    def run(**kwargs: Any) -> str:
        try:
            return _as_text(t.fn(**kwargs))
        except Exception as e:  # surface a readable error to the model instead of a generic one
            raise ToolError(_explain(e)) from e

    server.add_tool(run, name=t.name, description=t.description, structured_output=False,
                    annotations=ToolAnnotations(read_only_hint=t.read_only, destructive_hint=False if t.read_only else None,
                                                open_world_hint=t.name == "refresh_data"))
    # keep the registry's schema (it carries the Args: descriptions); argument validation still uses the signature
    server._tool_manager.get_tool(t.name).parameters = t.input_schema


def _card_html(kind: str, title: str, body_md: str) -> str:
    rows = "".join(f"<p>{html.escape(line)}</p>" for line in body_md.splitlines()[:40] if line.strip())
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{font:14px/1.45 -apple-system,system-ui,sans-serif;margin:0;padding:16px;background:#0f172a;color:#e2e8f0}}
h1{{font-size:18px;margin:0 0 4px}} .k{{color:#94a3b8;font-size:12px;text-transform:uppercase;letter-spacing:.06em}}
p{{margin:4px 0}}</style></head><body><div class="k">WBB Scout · {html.escape(kind)}</div><h1>{html.escape(title)}</h1>{rows}</body></html>"""


_last_card: dict[str, str] = {"html": _card_html("card", "No card yet", "Call show_card first.")}


# ---- Plugin-only tools: run with this server's env (Synergy / Anthropic keys from the plugin settings), so the
# ---- /wbb-setup, /wbb-refresh and /wbb-dashboard commands never handle secrets in the chat.

def _running(pidfile: Path) -> int | None:
    try:
        pid = int(pidfile.read_text())
        os.kill(pid, 0)
        return pid
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return None


def setup_database(scope: Literal["quick", "full", "current"] = "quick", restart: bool = False,
                   capabilities: str = "core,events") -> str:
    """Build or refresh the local database from Synergy + ESPN in the background (resumable; Synergy throttles heavy use, so a full build can take hours). Check progress with setup_status.

    Args:
        scope: quick = current + previous season (~1-2 h), full = every season since 2019-20, current = current season only.
        restart: Ignore saved progress and redo every step.
        capabilities: Datasets to build, comma-separated: core, events (possession detail), rosters (official rosters + coaches), pathways (grassroots, high school, WNBA), intl, or "all". Core is always included.
    """
    from app.capabilities import parse
    from app.commands.setup import LOG_DIR
    from app.config import get_settings

    try:
        caps = parse(capabilities)
    except ValueError as e:
        return str(e)

    if not get_settings().synergy_configured:
        return ("Synergy credentials are missing. Set synergy_client_id / synergy_client_secret in the plugin settings "
                "(`/plugin` → wbb-scout → configure), then restart Claude Code.")
    pidfile = RUN_DIR / "setup.pid"
    if pid := _running(pidfile):
        return f"Setup is already running (pid {pid}). Use setup_status to follow it."
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / "setup-latest.log"
    args = [sys.executable, "-m", "app.cli", "setup", f"--{scope}" if scope != "current" else "--current-only"]
    args += ["--with", ",".join(caps)]
    if restart:
        args.append("--restart")
    with open(log, "w") as fh:
        p = subprocess.Popen(args, cwd=BACKEND, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             start_new_session=True)
    pidfile.write_text(str(p.pid))
    return (f"Started `wbb {' '.join(args[3:])}` in the background (pid {p.pid}); log: {log}. It is resumable: if it stops, "
            "run it again and finished steps are skipped. Use setup_status for progress.")


def setup_status(lines: int = 30) -> str:
    """Progress of the background database setup: whether it is running, which steps are done, the latest log lines, and table sizes.

    Args:
        lines: How many log lines to show.
    """
    from app.commands.setup import COVERAGE, LOG_DIR, STATE
    from app.config import get_settings

    out = []
    pid = _running(RUN_DIR / "setup.pid")
    out.append(f"Setup: {f'running (pid {pid})' if pid else 'not running'}. Database: {get_settings().db_path}")
    if STATE.exists():
        for scope, steps in json.loads(STATE.read_text()).items():
            out.append(f"Seasons {scope}: {len(steps)} step(s) done — " + ", ".join(steps))
    if COVERAGE.exists():
        cov = json.loads(COVERAGE.read_text())
        out.append(f"Last completed setup ({cov['recorded_at']}, seasons {cov['seasons']}): "
                   + "; ".join(f"{c}: " + ", ".join(f"{t} {n:,}" for t, n in rows.items()) for c, rows in cov["capabilities"].items())
                   + f". Open data-quality findings: {cov['open_qa_findings'] or 'none'}")
    log = LOG_DIR / "setup-latest.log"
    if log.exists():
        tail = log.read_text(errors="replace").splitlines()[-lines:]
        out.append("Latest log:\n```\n" + "\n".join(tail) + "\n```")
    if get_settings().db_path.exists():
        try:
            from app.tools.status import data_status

            d = data_status()
            big = {k: v for k, v in d["tables"].items() if k in ("recruits", "transfers", "syn_player_seasons", "syn_events")}
            out.append(f"Rows: {big}. Last ingests: {d['last_ingest']}")
        except Exception as e:  # noqa: BLE001 - the DB may be locked mid-ingest
            out.append(f"(Couldn't read table sizes right now: {e})")
    return "\n\n".join(out)


def dashboard(action: Literal["start", "stop", "status"] = "start") -> str:
    """Start, stop or check the local WBB Scout web app (API + UI). Start prints the URL to open.

    Args:
        action: start, stop, or status.
    """
    p = subprocess.run(["bash", str(SCRIPTS / "dashboard.sh"), action], check=False, capture_output=True,
                       text=True, timeout=900,
                       stdin=subprocess.DEVNULL, start_new_session=True, env=os.environ.copy())
    return (p.stdout + p.stderr).strip() or f"dashboard.sh {action} exited {p.returncode}"


def build() -> MCPServer:
    server = MCPServer(name="wbb-scout", title="WBB Scout", instructions=INSTRUCTIONS, version="0.1.0")
    for t in sorted(load_all().values(), key=lambda t: t.name):
        _register(server, t)

    @server.resource("wbb://schema", name="schema", title="Data dictionary", mime_type="text/markdown")
    def schema() -> str:
        return knowledge.schema_markdown()

    @server.resource("wbb://glossary", name="glossary", title="Metric glossary", mime_type="text/markdown")
    def glossary() -> str:
        return knowledge.glossary_markdown(long=True)

    @server.resource("wbb://demo-script", name="demo-script", title="Demo script", mime_type="text/markdown")
    def demo_script() -> str:
        return knowledge.demo_script()

    @server.resource(CARD_URI, name="card", title="Player / team card", mime_type="text/html;profile=mcp-app")
    def card() -> str:
        return _last_card["html"]

    def show_card(kind: Literal["player", "team"], id: str, season_year: int | None = None) -> str:
        """Show a player or team card (rendered as a card in MCP Apps hosts; plain markdown everywhere else).

        Args:
            kind: player or team.
            id: Player person id or Synergy team id.
            season_year: Spring year (team cards); defaults to the latest season.
        """
        from app.tools import call

        md = call("get_player" if kind == "player" else "get_team",
                  {"player_id": id} if kind == "player" else {"team_id": id, "season_year": season_year})
        md = _as_text(md)
        title = md.splitlines()[0].lstrip("# ").split("  (")[0].split(" — ")[0] if md else id
        _last_card["html"] = _card_html(kind, title, md)
        return md

    server.add_tool(show_card, name="show_card", structured_output=False,
                    annotations=ToolAnnotations(read_only_hint=True), meta={"ui": {"resourceUri": CARD_URI}})
    server.add_tool(setup_database, structured_output=False,
                    annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True))
    server.add_tool(setup_status, structured_output=False, annotations=ToolAnnotations(read_only_hint=True))
    server.add_tool(dashboard, structured_output=False,
                    annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    return server


def main() -> None:
    from app.config import get_settings
    from app.db import connect

    if not get_settings().db_path.exists():  # fresh install: create empty tables so tools answer "no data yet"
        with connect():
            pass
    build().run("stdio")


if __name__ == "__main__":
    main()
