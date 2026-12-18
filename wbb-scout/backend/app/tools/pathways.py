"""AI Assistant / MCP tools: a player's grassroots-circuit, high-school and WNBA lines from Synergy."""

from __future__ import annotations

from app.api.util import clean, records
from app.tools import tool
from app.tools._fmt import player_url


def _pg(r: dict, key: str) -> float | None:
    g = r.get("games") or 0
    return round((r.get(key) or 0) / g, 1) if g else None


def _per_game(rows: list[dict]) -> list[dict]:
    return [{
        "level": r["level"], "league": r["league_name"], "season": r["season_name"], "team": r["team_name"],
        "division": r["division"], "tier": r.get("tier"), "games": r.get("games") or 0, "mpg": _pg(r, "minutes"), "ppg": _pg(r, "points"),
        "rpg": _pg(r, "rebounds"), "apg": _pg(r, "assists"), "spg": _pg(r, "steals"), "bpg": _pg(r, "blocks"),
        "tpg": _pg(r, "turnovers"),
        "fg": f"{r.get('fgm') or 0}/{r.get('fga') or 0}", "fg3": f"{r.get('fg3m') or 0}/{r.get('fg3a') or 0}",
        "ft": f"{r.get('ftm') or 0}/{r.get('fta') or 0}", "ts": r.get("ts"), "ppp": r.get("ppp"),
        "shot_quality": r.get("shot_quality"), "shot_making": r.get("shot_making"), "role": r.get("offensive_role"),
        "synergy_projected_ppg": r.get("proj_points"), "synergy_projected_ppp": r.get("proj_ppp"),
    } for r in rows]


@tool(read_only=True)
def get_pathways(player: str) -> dict:
    """A player's season lines from Synergy outside the D1 seasons get_player covers: girls' grassroots circuits (Nike EYBL,
    Adidas, Under Armour, P32, PRO16), high school, junior college, college in any division (including D1 seasons
    before 2019-20, so a WNBA player's college years), clubs outside the US, and the WNBA. Per-game box, shooting, PPP,
    offensive role, Synergy's own projection and comps, and play types for her latest real sample. Works for prospects,
    D2 / NAIA / JUCO players, overseas pros and WNBA players as well as current D1 players.

    Args:
        player: Name (partial ok), a person id from search_players, or any Synergy player id.
    """
    from app.pathways import player as f
    from app.pathways import search

    p = f(player)
    others = []
    if not p:
        hits = search(player, 8)
        if hits.empty:
            return {"error": f"no grassroots, high-school or WNBA lines for {player!r}"}
        p = f(hits["person_id"].iloc[0])
        others = [{"name": h.name, "id": h.person_id, "last": f"{h.last_team} · {h.last_league} {h.last_year}"}
                  for h in hits.iloc[1:].itertuples()]
    me = p["player"]
    keep = ["person_id", "name", "d1_player_id", "levels", "last_league", "last_team", "last_year", "est_class_year",
            "recruit_class_year", "recruit_rank"]
    return clean({
        "player": {k: me.get(k) for k in keep}, "page": player_url(me.get("d1_player_id") or me["person_id"]),
        "lines": _per_game(records(p["lines"])),
        "play_types": {"of": p["play_types_of"], "rows": records(p["play_types"])},
        "synergy_comps": records(p["comps"]),
        "notes": ("games = games Synergy logged, not the full schedule. est_class_year comes from her age groups "
                  "(17U in summer 2025 = class of 2026); recruit_* is an ESPN recruit matched by name and class."),
        **({"other_matches": others} if others else {}),
    })


@tool(read_only=True)
def recruiting_board(class_year: int | None = None, query: str | None = None, uncommitted_only: bool = False,
                     limit: int = 40) -> dict:
    """The current recruiting board for a class that has not reached college yet: every ESPN-ranked recruit (rank, position,
    height, hometown, commitment) and every unranked player Synergy has on a girls' grassroots circuit in that class, each
    with her latest circuit summer (games, points per game, PPP, role) and Synergy's own projected scoring. Use find_recruits
    for classes already in college and how they turned out.

    Args:
        class_year: HS graduation year. Omit for the next class to sign.
        query: Filter by player, club or school name.
        uncommitted_only: Only players with no college commitment on record (commitments are known for ESPN-ranked players only).
        limit: Max rows.
    """
    from app.pathways import prospect_classes, prospects

    classes = prospect_classes()
    if not classes:
        return {"error": "no upcoming classes loaded"}
    year = class_year if class_year in classes else classes[0]
    rows = records(prospects(year, query, uncommitted_only, limit))
    for r in rows:
        r["page"] = player_url(r["page_id"]) if r.get("page_id") else None
    return clean({"class_year": year, "classes_available": classes, "rows": rows,
                  "note": "ESPN-ranked first in rank order, then Synergy circuit players by projected scoring. A Synergy-only "
                          "player's class comes from her age group and is the earliest she can be; no commitment data for them."})
