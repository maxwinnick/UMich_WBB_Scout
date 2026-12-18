"""Lookups shared by the rosters API routes and AI-assistant tools."""

from __future__ import annotations

from app.db import query_df


def person_of(player_id: str) -> str:
    """Synergy per-school id or career id -> career (person) id."""
    m = query_df("SELECT career_id FROM syn_player_map WHERE player_id = ? OR career_id = ? LIMIT 1", [player_id, player_id])
    return m["career_id"].iloc[0] if not m.empty else player_id


def player_history(player_id: str) -> dict | None:
    from app.eligibility import for_person

    pid = person_of(player_id)
    ro = query_df("""SELECT o.season_year, o.team_id, t.full_name AS team, o.number, o.position, o.height_in,
                            o.academic_year_raw, o.class_code, o.redshirt, o.hometown, o.high_school, o.previous_school,
                            o.source, o.url
                     FROM official_rosters o LEFT JOIN syn_teams t USING (team_id)
                     WHERE o.person_id = ? ORDER BY o.season_year""", [pid])
    elig = {r["season_year"]: r for r in for_person(pid)}
    if ro.empty and not elig:
        return None
    seasons = []
    years = sorted(set(ro["season_year"].astype(int)) | set(elig))
    for y in years:
        r = ro[ro["season_year"] == y]
        e = elig.get(y, {})
        row = r.iloc[0].to_dict() if not r.empty else {"season_year": y, "team_id": e.get("team_id"), "team": None}
        row.update({"on_roster": not r.empty, "games": e.get("games"), "seasons_used": e.get("seasons_used"),
                    "eligibility_left": e.get("eligibility_left"), "status_next": e.get("status"),
                    "next_team": e.get("next_team"), "evidence": e.get("evidence") or []})
        seasons.append(row)
    last = elig[max(elig)] if elig else {}
    return {"person_id": pid, "entry_year": last.get("entry_year"), "entry_source": last.get("entry_source"),
            "covid": last.get("covid"), "seasons": seasons}
