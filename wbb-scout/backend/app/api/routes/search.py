"""Player search across D1, international (FIBA) players and unlinked recruits."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.util import clean

router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("")
def search(q: str = "", limit: int = 8):
    from app.search import search_people

    return clean(search_people(q, min(max(limit, 1), 25)))
