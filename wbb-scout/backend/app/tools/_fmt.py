"""Formatting helpers for tool output: compact markdown tables and deep links into the web UI."""

from __future__ import annotations

import math
import os
from collections.abc import Iterable
from typing import Any

# The plugin's /wbb-dashboard starts the UI here; override with WBB_UI_URL.
UI = os.environ.get("WBB_UI_URL", "http://localhost:5173").rstrip("/")


def player_url(player_id: str) -> str:
    return f"{UI}/players/{player_id}"


def team_url(team_id: str, season_year: int | None = None) -> str:
    return f"{UI}/teams/{team_id}" + (f"?season={season_year}" if season_year else "")


def plink(name: Any, player_id: Any) -> str:
    return f"[{name}]({player_url(player_id)})" if player_id and isinstance(player_id, str) else str(name)


def tlink(name: Any, team_id: Any, season_year: int | None = None) -> str:
    return f"[{name}]({team_url(team_id, season_year)})" if team_id and isinstance(team_id, str) else str(name)


def fmt(v: Any, digits: int = 1) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.{digits}f}" if abs(v) >= 10 else f"{v:.3g}"
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    try:  # numpy scalars
        import numpy as np
        if isinstance(v, np.generic):
            return fmt(v.item(), digits)
    except ImportError:  # pragma: no cover
        pass
    return str(v).replace("|", "/").replace("\n", " ")


def table(rows: Iterable[dict], cols: list[str] | dict[str, str], limit: int | None = None) -> str:
    """Markdown table; `cols` maps row key -> header (or a list of keys)."""
    heads = cols if isinstance(cols, dict) else {c: c for c in cols}
    rows = list(rows)
    shown = rows[:limit] if limit else rows
    if not shown:
        return "_(no rows)_"
    out = ["| " + " | ".join(heads.values()) + " |", "|" + "---|" * len(heads)]
    out += ["| " + " | ".join(fmt(r.get(k)) for k in heads) + " |" for r in shown]
    if limit and len(rows) > limit:
        out.append(f"_…{len(rows) - limit} more rows not shown_")
    return "\n".join(out)


def latest_team_season() -> int:
    from app.teams import team_seasons_available

    years = team_seasons_available()
    if not years:
        raise ValueError("No team seasons loaded yet. Run /wbb-scout:wbb-setup (or `wbb setup --quick`) first.")
    return years[-1]
