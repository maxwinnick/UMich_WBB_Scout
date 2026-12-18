"""AI Assistant / MCP tools: where players come from (states, metros, regions, countries) and AAU programs."""

from __future__ import annotations

from typing import Literal

from app.api.util import clean
from app.tools import tool
from app.tools._fmt import fmt, plink, table, tlink

Level = Literal["state", "metro", "region", "division", "country"]


@tool(read_only=True)
def geo_summary(level: Level = "state", since: int | None = None, sort: Literal["players", "stars", "unranked_stars", "star_rate", "value_over_rank"] = "players",
                limit: int = 25) -> str:
    """Talent by origin: D1 players, rotation players, starters, Stars, WNBA, ESPN top-100 count, unranked Stars (missed by ESPN), star rate and value over rank per area.

    Args:
        level: state (2-letter codes), metro, region, division (Census), or country.
        since: Only players whose first college season is this spring year or later.
        sort: Column to rank areas by (descending).
        limit: Max areas.
    """
    from app.pipelines import geo_summary as f

    rows = sorted(clean(f(level, since)), key=lambda r: -(r.get(sort) or 0))
    return f"Origins by {level}" + (f" (first season ≥ {since})" if since else "") + ":\n\n" + table(
        rows, {"area": level.title(), "label": "Name", "players": "Players", "rotation": "Rotation", "starters": "Starters",
               "stars": "Stars", "unranked_stars": "Unranked stars", "star_rate": "Star rate", "wnba": "WNBA",
               "top100": "ESPN top 100", "value_over_rank": "Value over rank", "in_state": "In-state"}, limit)


@tool(read_only=True)
def area_detail(level: Level, area: str) -> str:
    """One area in depth: its best players, the colleges they went to, top high schools, AAU programs and metros.

    Args:
        level: state, metro, region, division, or country.
        area: Area name as geo_summary shows it, e.g. "TX", "Houston", "South", "Australia".
    """
    from app.pipelines import area_detail as f

    d = clean(f(level, area))
    if not d.get("players"):
        return f"No players found for {level} '{area}'. Use geo_summary to see valid area names."
    players = [{**p, "player": plink(p["name"], p["player_id"])} for p in d["players"]]
    dest = [{**r, "team_l": tlink(r["team"], r["team_id"])} for r in d["destinations"]]
    return "\n\n".join([
        f"## {d['label']} ({d['n']} D1 players). In-state {fmt(d['in_state'])}, median {fmt(d['median_miles'], 0)} miles from home.",
        "### Top players\n" + table(players, {"player": "Player", "city": "City", "last_team": "Team", "first_year": "First season",
                                              "peak_pct": "Peak CIS pct", "star": "Star", "rank": "ESPN rank", "class_year": "Class",
                                              "aau_program": "AAU", "role": "Role"}, 20),
        "### Colleges they chose\n" + table(dest, {"team_l": "Team", "conference": "Conf", "players": "Players", "stars": "Stars"}),
        "### High schools\n" + table(d["high_schools"], {"high_school": "High school", "players": "Players", "stars": "Stars", "best_rank": "Best rank"}),
        "### AAU programs\n" + table(d["aau"], {"aau_program": "Program", "aau_circuit": "Circuit", "players": "Players", "stars": "Stars"}),
        "### Metros\n" + table(d["metros"], {"metro": "Metro", "players": "Players", "stars": "Stars"}),
    ])


@tool(read_only=True)
def aau_programs(circuit: str | None = None, limit: int = 25) -> str:
    """AAU / grassroots programs ranked by Stars produced: players, starters, Stars, WNBA, ESPN top 100, value over rank, power-conference share.

    Args:
        circuit: EYBL, 3SSB, or UAA. Omit for all circuits.
        limit: Max programs.
    """
    from app.pipelines import aau_programs as f

    return table(clean(f(circuit)), {"aau_program": "Program", "aau_circuit": "Circuit", "home_metro": "Metro", "players": "Players",
                                     "starters": "Starters", "stars": "Stars", "wnba": "WNBA", "top100": "ESPN top 100",
                                     "value_over_rank": "Value over rank", "power_share": "Power-conf share"}, limit)
