"""Staff ratings: the home program's coaches rate the players they have coached at any school."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.util import clean

router = APIRouter(prefix="/api/staff-ratings", tags=["staff ratings"])


class RateIn(BaseModel):
    """Only the fields sent are changed; send null to clear one."""
    player_id: str
    season_year: int
    team_id: str
    rating: float | None = None       # overall output that season, 1-5
    offense: float | None = None      # 1-5
    defense: float | None = None      # 1-5
    talent: float | None = None       # 1-5, apart from the team around her
    confidence: float | None = None   # 1-3: how well the coach knows her
    notes: str | None = None


@router.get("/home")
def home():
    from app.staff_calibration import home_team

    return clean(home_team())


@router.get("/staff")
def staff():
    from app.staff_calibration import staff as f

    return clean(f())


@router.get("/ballot/{coach_id}")
def ballot(coach_id: str):
    from app.staff_calibration import ballot as f

    return clean(f(coach_id))


@router.put("/ballot/{coach_id}")
def rate(coach_id: str, body: RateIn):
    from app.staff_calibration import rate as f

    try:
        sent = body.model_fields_set - {"player_id", "season_year", "team_id"}
        return clean(f(coach_id, body.player_id, body.season_year, body.team_id, **{k: getattr(body, k) for k in sent}))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/results")
def results():
    from app.staff_calibration import results as f

    return clean(f())
