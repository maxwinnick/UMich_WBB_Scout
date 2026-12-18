"""International (FIBA youth) players projected to D1."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.util import clean, records

router = APIRouter(prefix="/api/intl", tags=["international"])


@router.get("/summary")
def summary():
    from app.intl_model import summary as f

    return clean(f())


@router.get("/competitions")
def competitions(age_tier: str | None = None, min_players: int = 1):
    from app.intl_model import competitions as f

    return records(f(age_tier, min_players))


@router.get("/filters")
def filters():
    from app.intl_model import filters as f

    return clean(f())


@router.get("/prospects")
def prospects(status: str | None = "Prospect", comp_id: str | None = None, age_tier: str | None = None,
              country: str | None = None, position: str | None = None, region: str | None = None,
              min_minutes: float = 80, limit: int = 200, q: str | None = None):
    """`q` is a name search across every FIBA player, whatever the other filters say."""
    from app.intl_model import prospects as f

    return records(f(status or None, comp_id, age_tier, country, position, region, min_minutes, limit, q))


@router.get("/players/{key}")
def player(key: str):
    """FIBA profile + projection by career id, Synergy player id, or D1 person id (player pages).

    `null` (not 404) when the player has no FIBA data, so every player page can ask without logging errors."""
    from app.intl_model import player as f

    p = f(key, by_name=False)  # an id that matches nobody must not fall back to "a name a bit like it"
    if not p:
        return None
    return clean({"player": p["player"], "lines": records(p["lines"]), "similar": records(p["similar"]),
                  "club": records(p["club"])})
