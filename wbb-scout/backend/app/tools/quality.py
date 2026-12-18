"""Data-quality and shoe-circuit tools."""

from __future__ import annotations

from app.db import query_df
from app.tools import tool


def _round(rows: list[dict], nd: int = 2) -> list[dict]:
    return [{k: round(v, nd) if isinstance(v, float) else v for k, v in r.items()} for r in rows]


@tool(read_only=True)
def data_quality_summary() -> dict:
    """Dataset health: recruit link rates, circuit coverage (Synergy league seasons and how many players reached D1), open QA issues by check, ingest ages."""
    from app.quality import summary

    s = summary()
    by_check: dict[str, dict] = {}
    for r in s["issues_by_check"]:
        if r["status"] == "open":
            by_check.setdefault(r["check_name"], {})[r["severity"]] = int(r["n"])
    return {"last_run": s["last_run"], "kpis": s["kpis"], "open_issues_by_check": by_check,
            "circuits": _round(s["circuits"]), "ingest_age_days": {k: v["age_days"] for k, v in s["ingests"].items()}}


def _resolve_person(player: str) -> tuple[str | None, str | None]:
    """Accept a Synergy career/player id or a name."""
    hit = query_df("""SELECT coalesce(m.career_id, s.player_id) AS pid, any_value(s.name) AS name
                      FROM syn_player_seasons s LEFT JOIN syn_player_map m USING (player_id)
                      WHERE s.player_id = ? OR m.career_id = ? GROUP BY 1""", [player, player])
    if len(hit):
        return hit["pid"].iloc[0], hit["name"].iloc[0]
    hit = query_df("""SELECT coalesce(m.career_id, s.player_id) AS pid, any_value(s.name) AS name, max(s.season_year) AS y
                      FROM syn_player_seasons s LEFT JOIN syn_player_map m USING (player_id)
                      WHERE s.name ILIKE ? GROUP BY 1 ORDER BY y DESC LIMIT 1""", [f"%{player}%"])
    return (hit["pid"].iloc[0], hit["name"].iloc[0]) if len(hit) else (None, None)


@tool(read_only=True)
def player_data_issues(player: str) -> dict:
    """Data confidence score and every QA issue (conflicting heights/hometowns/schools, link problems) for one player.

    Args:
        player: Synergy player/career id, or a player name (partial match, most recent player wins).
    """
    from app.quality import player_quality

    pid, name = _resolve_person(player)
    if not pid:
        return {"error": f"no player matching {player!r}"}
    q = player_quality(pid)
    return {"player_id": pid, "name": name, "confidence": q["confidence"], "band": q["band"], "factors": q["factors"],
            "issues": [{k: i[k] for k in ("check_name", "severity", "status", "details")} for i in q["issues"]],
            "overrides": [{k: o[k] for k in ("field", "value", "reason")} for o in q["overrides"]]}
