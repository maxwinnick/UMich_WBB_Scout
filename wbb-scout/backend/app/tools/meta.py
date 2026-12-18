"""AI Assistant / MCP tools: glossary, data dictionary, calibration labels, data refresh."""

from __future__ import annotations

import subprocess
import sys
from typing import Literal

from app.knowledge import glossary, schema_markdown
from app.tools import tool
from app.tools._fmt import player_url


@tool(read_only=True)
def explain_metric(term: str) -> str:
    """Plain-English definition of a metric or concept used in the app (CIS, value over rank, tiers, PPP, usage, needs, comps...).

    Args:
        term: Glossary key or words from its title, e.g. "cis", "value over rank", "portal fit". Use "all" to list every term.
    """
    g = glossary()
    if term.strip().lower() == "all":
        return "\n".join(f"- `{k}`: {t['title']}" for k, t in g.items())
    key = term.strip().lower().replace(" ", "_")
    hits = [g[key]] if key in g else [t for k, t in g.items()
                                      if term.lower() in t["title"].lower() or term.lower() in k.replace("_", " ")]
    if not hits:
        hits = [t for t in g.values() if term.lower() in (t["short"] + t.get("long", "")).lower()][:3]
    if not hits:
        return f"No glossary entry for '{term}'. Try explain_metric('all')."
    out = []
    for t in hits[:3]:
        out.append(f"**{t['title']}** ({t.get('group', '')}): {t['short']}")
        for f, lab in [("long", ""), ("formula", "Formula: "), ("source", "Source: ")]:
            if t.get(f):
                out.append(f"{lab}{t[f]}")
    return "\n\n".join(out)


@tool(read_only=True)
def describe_schema(table: str | None = None) -> str:
    """Data dictionary for the local database: main tables, keys and the columns worth querying with run_sql.

    Args:
        table: One table name for just that table; omit for all.
    """
    return schema_markdown(table)


@tool(read_only=False)
def label_player(player_id: str, name: str, label: Literal["Success", "Solid", "Disappointing", "clear"], note: str = "") -> str:
    """Record a staff calibration label for a player (used to measure and tune the outcome model). Only call when the user explicitly asks to label someone.

    Args:
        player_id: Person id (from search_players).
        name: Player name, stored with the label.
        label: Success, Solid, Disappointing, or "clear" to remove the label.
        note: Optional reason.
    """
    from app.calibration import set_label

    set_label(player_id, name, None if label == "clear" else label, note, by="AI Assistant")
    return (f"Removed the label for {name}." if label == "clear" else f"Labeled {name} as **{label}**.") + \
        f" ({player_url(player_id)}) The Calibration page shows how labels agree with the model."


@tool(read_only=False)
def refresh_data(scope: Literal["current", "quick"] = "current") -> str:
    """Start a background data refresh from Synergy + ESPN (uses the user's Synergy key; can take 30+ minutes and Synergy throttles heavy use). Only call when the user asks.

    Args:
        scope: current = the current season only; quick = current + previous season (same as `wbb setup --quick`).
    """
    from app.commands.setup import LOG_DIR

    args = ["setup", "--quick"] + (["--current-only"] if scope == "current" else [])
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / "refresh.log"
    with open(log, "a") as fh:
        p = subprocess.Popen([sys.executable, "-m", "app.cli", *args], stdout=fh, stderr=subprocess.STDOUT,
                             start_new_session=True)
    return (f"Started `wbb {' '.join(args)}` in the background (pid {p.pid}); progress is logged to {log}. "
            "New data shows up in the app within 10 minutes of each step finishing.")
