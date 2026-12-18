"""Grassroots circuits, high school and WNBA lines (Synergy)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.util import clean, records

router = APIRouter(prefix="/api/pathways", tags=["pathways"])


@router.get("/summary")
def summary():
    from app.pathways import summary as f

    return records(f())


@router.get("/players/{key}")
def player(key: str):
    """Her pathways profile by person id, D1 person id or any Synergy player id.

    `null` (not 404) when she has no pathways line, so every player page can ask without logging errors."""
    from app.pathways import player as f

    try:
        p = f(key)
    except Exception:  # noqa: BLE001 - the pathways tables are optional
        return None
    if not p:
        return None
    return clean({"player": p["player"], "lines": records(p["lines"]), "headline": p["headline"], "comps": records(p["comps"]), "play_types": records(p["play_types"]),
                  "play_types_of": p["play_types_of"]})
