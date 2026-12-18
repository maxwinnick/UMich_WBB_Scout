"""Official rosters, eligibility, coverage, and conflicts with other sources."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.util import clean

router = APIRouter(prefix="/api/rosters", tags=["rosters"])


@router.get("/coverage")
def coverage():
    """Summary + one row per team-season (status, source, players, linked)."""
    from app.rosters_checks import coverage_summary, coverage_table

    return clean({"summary": coverage_summary(), "team_seasons": coverage_table()})


@router.get("/team/{team_id}")
def team(team_id: str, season_year: int):
    """Official roster rows with eligibility after that season."""
    from app.eligibility import team_eligibility

    return clean(team_eligibility(team_id, season_year))


@router.get("/player/{player_id}")
def player(player_id: str):
    """Roster history (one entry per season on an official roster) + eligibility after each season."""
    from app.rosters_tools import player_history

    h = player_history(player_id)
    if h is None:
        raise HTTPException(404, "no official-roster history")
    return clean(h)


@router.get("/conflicts")
def conflicts(field: str | None = None, limit: int = 500):
    """Official roster vs ESPN / recruiting data: height, hometown, high school, class year."""
    from app.rosters_checks import all_conflicts

    out = all_conflicts()
    if field:
        out = [c for c in out if c.get("field") == field]
    return clean(out[:limit])
