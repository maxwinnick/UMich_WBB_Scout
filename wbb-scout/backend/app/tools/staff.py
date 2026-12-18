"""AI Assistant / MCP tools: what the home staff think of the players they have coached."""

from __future__ import annotations

from app.api.util import clean
from app.tools import tool


@tool(read_only=True)
def staff_ratings(player: str | None = None) -> dict:
    """Ratings the home program's coaches gave players they have coached, entered on the Staff ratings page: overall output,
    offense, defense and talent apart from her team (each 1-5, for one season) with notes, and how the staff's view lines
    up with the model. With `player`, her ratings by coach.

    Args:
        player: Name (partial ok) or person id. Omit for the staff-wide summary and the biggest disagreements with the model.
    """
    from app.db import query_df
    from app.staff_calibration import home_team, results

    out: dict = {"program": home_team()["name"], "scale": "1 little impact, 2 situational, 3 solid rotation, 4 high-level starter, 5 all-conference"}
    if player:
        from app.tools.quality import _resolve_person

        pid, name = _resolve_person(player)
        if not pid:
            return {**out, "error": f"no D1 player matching {player!r}"}
        r = query_df("""SELECT c.name AS coach, r.season_year, t.full_name AS team, r.rating AS overall, r.offense, r.defense,
                               r.talent, r.confidence AS knows_her_1_to_3, r.notes
                        FROM staff_ratings r LEFT JOIN coaches c USING (coach_id) LEFT JOIN syn_teams t USING (team_id)
                        WHERE r.player_id = ? AND coalesce(r.rating, r.offense, r.defense, r.talent) IS NOT NULL
                        ORDER BY r.season_year DESC""", [pid])
        return clean({**out, "player": name, "player_id": pid, "ratings": r.to_dict("records"),
                      "note": None if len(r) else "No coach on the staff has rated her yet."})
    res = results()
    if not res["n_ratings"]:
        return {**out, "note": "No ratings entered yet. Coaches rate players on the Staff ratings page."}
    return clean({**out, **res, "how_to_read": "vs_output / vs_talent are Spearman rank agreement between the staff consensus and the "
                  "model's Contextual Impact / Team-Neutral Talent percentile. gap = staff rating minus the model's percentile cut into fifths."})
