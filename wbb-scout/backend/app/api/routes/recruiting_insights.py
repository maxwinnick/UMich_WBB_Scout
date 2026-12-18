"""Grade vs rank, and where Stars come from (incl. players outside ESPN's top 100)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.util import clean

router = APIRouter(prefix="/api/recruiting", tags=["recruiting"])


@router.get("/grade-vs-rank")
def grade_vs_rank():
    from app.recruiting_insights import grade_vs_rank as f

    return clean(f())


@router.get("/star-sources")
def star_sources(power_only: bool = False, min_class: int = 2020, max_class: int | None = None):
    from app.recruiting_insights import star_sources as f

    return clean(f(min_class, max_class, power_only))


@router.get("/outside-top100")
def outside_top100(class_year: int | None = None, status: str | None = None, min_tier: str = "Starter",
                   power_only: bool = False, limit: int = 200):
    from app.recruiting_insights import outside_top100 as f

    return clean(f(class_year, status, min_tier, power_only, limit=limit))
