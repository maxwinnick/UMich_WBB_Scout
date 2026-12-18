"""Official athletic-department rosters and the eligibility engine, for the AI Assistant / MCP."""

from __future__ import annotations

import pandas as pd

from app.tools import tool


@tool(read_only=True)
def get_official_roster(team: str, season_year: int | None = None) -> dict:
    """Official roster for a team-season (from the athletics site or a Wayback snapshot): number, class, height, hometown, previous school, eligibility left.

    Args:
        team: Synergy team id or team name, e.g. "Iowa Hawkeyes".
        season_year: Spring year of the season, e.g. 2027 for 2026-27. Defaults to the latest roster.
    """
    from app.db import query_df
    from app.eligibility import _resolve_team, team_eligibility

    tid = _resolve_team(team)
    if tid is None:
        return {"error": f"team not found: {team}"}
    if season_year is None:
        y = query_df("SELECT max(season_year) y FROM official_rosters WHERE team_id = ?", [tid])["y"].iloc[0]
        if pd.isna(y):
            return {"error": "no official roster for this team"}
        season_year = int(y)
    ro = query_df("""SELECT name, number, position, height_in, academic_year_raw, hometown, high_school, previous_school,
                            source, url FROM official_rosters WHERE team_id = ? AND season_year = ?""", [tid, season_year])
    if ro.empty:
        return {"error": f"no official roster for {season_year - 1}-{str(season_year)[-2:]}"}
    elig = {e["name"]: e for e in team_eligibility(tid, season_year)}
    players = []
    for r in ro.to_dict("records"):
        e = elig.get(r["name"], {})
        players.append({k: v for k, v in {**r, "eligibility_left_after": e.get("eligibility_left"),
                                          "next_season": e.get("status"), "url": None}.items() if v is not None})
    return {"team_id": tid, "season": f"{season_year - 1}-{str(season_year)[-2:]}", "source": ro["source"].iloc[0],
            "url": ro["url"].iloc[0], "players": players}


@tool(read_only=True)
def eligibility_for(player_id: str) -> dict:
    """A player's eligibility by season: class on the official roster, seasons used, eligibility left, next-season status, and the evidence.

    Args:
        player_id: Synergy player id or career (person) id.
    """
    from app.rosters_tools import player_history

    h = player_history(player_id)
    if h is None:
        return {"error": "no official-roster or Synergy history for this player"}
    keep = ("season_year", "team", "academic_year_raw", "games", "seasons_used", "eligibility_left", "status_next",
            "next_team", "evidence")
    h["seasons"] = [{k: s.get(k) for k in keep if s.get(k) is not None} for s in h["seasons"]]
    return h
