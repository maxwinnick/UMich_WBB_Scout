"""Coaching staffs, careers, the carousel and coaching trees (from official athletics roster pages)."""

from __future__ import annotations

from app.tools import tool


def _coach_id(coach: str) -> str | None:
    from app.coaches import name_key
    from app.db import query_df

    if coach.startswith("c-"):
        return coach
    df = query_df("SELECT coach_id, name, head_coach_years FROM coaches")
    df = df[df["name"].map(name_key) == name_key(coach)]
    if df.empty:
        df = query_df("SELECT coach_id, head_coach_years FROM coaches WHERE lower(name) LIKE ?", [f"%{coach.lower()}%"])
    return None if df.empty else df.sort_values("head_coach_years", ascending=False)["coach_id"].iloc[0]


@tool(read_only=True)
def get_staff(team: str, season_year: int | None = None) -> dict:
    """A team's coaching staff for a season (titles, tenure at the school, head-coach years), staff continuity by season, and that offseason's arrivals/departures.

    Args:
        team: Synergy team id or team name, e.g. "Iowa Hawkeyes".
        season_year: Spring year, e.g. 2027 for 2026-27. Defaults to the latest season with staff data.
    """
    from app.api.routes.coaches import team_staff
    from app.eligibility import _resolve_team

    tid = _resolve_team(team)
    if tid is None:
        return {"error": f"team not found: {team}"}
    out = team_staff(tid, season_year)
    keep = ("name", "title", "title_norm", "tenure", "head_coach_years", "coach_id", "is_recruiting")
    out["staff"] = [{k: s.get(k) for k in keep if s.get(k) is not None} for s in out["staff"]]
    out["moves"] = [{k: m.get(k) for k in ("name", "kind", "from_name", "from_title", "to_name", "to_title")}
                    for m in out["moves"]]
    out.pop("team", None)
    return out


@tool(read_only=True)
def coach_career(coach: str) -> dict:
    """A coach's career: every stint (school, years, title), moves, head coaches they served under, assistants they produced, and impact (players who followed them to a new school, development score).

    Args:
        coach: Coach name (e.g. "Jan Jensen") or coach id (c-...).
    """
    from app.api.routes.coaches import coach as get

    cid = _coach_id(coach)
    if cid is None:
        return {"error": f"coach not found: {coach}"}
    d = get(cid)
    pick = lambda rows, keys: [{k: r.get(k) for k in keys if r.get(k) is not None} for r in rows]
    return {"coach": {k: d["coach"].get(k) for k in ("coach_id", "name", "current_title", "team_name", "head_coach_years",
                                                     "n_schools", "first_seen", "last_seen", "needs_review")},
            "stints": pick(d["tenures"], ("team_name", "start_year", "end_year", "title_norm")),
            "moves": pick(d["moves"], ("season_year", "kind", "from_name", "from_title", "to_name", "to_title")),
            "served_under": pick(d["served_under"], ("name", "team_name", "first_year", "last_year", "seasons")),
            "assistants": pick(d["assistants"], ("name", "team_name", "seasons", "graduated", "current_title_norm"))[:40],
            "impact": {"followers": pick(d["impact"]["transfer_pull"], ("name", "season_year", "from_team_name", "to_team_name")),
                       "recruit_follow": d["impact"]["recruit_follow"], "development": d["impact"]["development"]}}


@tool(read_only=True)
def coaching_carousel(season_year: int | None = None, kind: str | None = None) -> dict:
    """Coaching carousel for one offseason: head-coach hires, promotions, lateral moves, departures, newcomers (on-court titles only).

    Args:
        season_year: First season in the new role (spring year), e.g. 2025 for moves into 2024-25. Defaults to the latest.
        kind: Optional filter: hire_hc, promotion, lateral, departure, new_to_d1, returned.
    """
    from app.api.routes.coaches import carousel

    d = carousel(season_year, kind)
    d["moves"] = [{k: m.get(k) for k in ("name", "kind", "from_name", "from_title", "to_name", "to_title")}
                  for m in d["moves"]][:300]
    return d


@tool(read_only=True)
def coach_tree(coach: str, depth: int = 2) -> dict:
    """A coach's coaching tree: assistants who served under them (and, depth 2, those assistants' own staffs once they became head coaches), plus who they served under.

    Args:
        coach: Coach name or id.
        depth: Levels down the tree (1-3).
    """
    from app.api.routes.coaches import _tree

    cid = _coach_id(coach)
    if cid is None:
        return {"error": f"coach not found: {coach}"}
    t = _tree(cid, max(1, min(depth, 3)), 1)
    names = {n["coach_id"]: n["name"] for n in t["nodes"]}
    return {"root": names.get(cid), "edges": [{"head": names.get(e["head_id"]), "assistant": names.get(e["assistant_id"]),
                                               "school": e.get("team_name"), "seasons": e.get("seasons"),
                                               "assistant_became_hc": e.get("graduated")} for e in t["edges"]]}
