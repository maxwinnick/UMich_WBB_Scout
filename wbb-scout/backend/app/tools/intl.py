"""AI Assistant / MCP tools: FIBA youth competitions and international players projected to D1."""

from __future__ import annotations

from typing import Literal

from app.api.util import clean, records
from app.tools import tool
from app.tools._fmt import player_url

_KEEP = ["name", "country", "status", "best_comp", "age_tier", "position", "last_fiba_year", "pts40", "reb40", "ast40",
         "ts", "proj_fresh", "proj_fresh_lo", "proj_fresh_hi", "proj_outcome", "d1_first_team", "fresh_pct",
         "outcome_pct", "outcome_tier", "career_id"]


def _round(rows: list[dict]) -> list[dict]:
    return [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items() if k in _KEEP} for r in rows]


@tool(read_only=True)
def intl_competitions(age_tier: Literal["U16", "U17", "U18", "U19", "U20"] | None = None) -> dict:
    """FIBA women's youth competitions ranked by how their players translate to D1: translation factor, D1 rate, typical freshman outcome.

    Args:
        age_tier: Only one age group.
    """
    from app.intl_model import competitions, summary

    s = summary()
    cols = ["name", "age_tier", "division", "region", "players", "d1_players", "d1_rate", "effect", "pts40_factor",
            "ref_proj_fresh", "mean_fresh", "mean_outcome", "star_rate"]
    return clean({
        "how_to_read": ("pts40_factor: D1 freshman pts/40 per FIBA pts/40 for players who made the jump "
                        "(15 pts/40 x 0.75 = ~11 as a freshman). ref_proj_fresh: projected freshman impact percentile "
                        "for the same 15-pts/40 line in each competition; effect = that minus the median competition."),
        "validation": {k: (s.get("fresh_pct") or {}).get(k) for k in ("n", "mae", "baseline_mae", "spearman", "r2")},
        "competitions": records(competitions(age_tier)[cols]),
    })


@tool(read_only=True)
def intl_prospects(country: str | None = None, age_tier: Literal["U18", "U19", "U20"] | None = None,
                   position: Literal["G", "W", "F"] | None = None, competition: str | None = None,
                   status: Literal["Prospect", "D1", "Other"] = "Prospect", limit: int = 25) -> list:
    """International (and US youth national-team) players ranked by projected D1 freshman impact percentile, with an 80% range.

    Args:
        country: e.g. "Spain", "Australia", "USA".
        age_tier: Age group of her most recent FIBA youth event.
        position: Rough G / W / F from her box profile.
        competition: Substring of the competition name, e.g. "Europe U18 - Division A".
        status: Prospect = recent U18-U20 player not yet in D1; D1 = already in college (back-test); Other.
        limit: Max rows.
    """
    from app.intl_model import competitions, prospects

    comp_id = None
    if competition:
        cs = competitions()
        hit = cs[cs["name"].str.contains(competition, case=False, regex=False)]
        comp_id = hit["comp_id"].iloc[0] if not hit.empty else None
    return clean(_round(records(prospects(status, comp_id, age_tier, country, position, None, 80, limit))))


@tool(read_only=True)
def project_international_player(player: str) -> dict:
    """Projection card for one FIBA player: national-team lines (youth and senior), club seasons outside the US, projected D1 freshman and career impact with range, and the 5 most similar past players and how they did in D1.

    Args:
        player: Name (partial ok), Synergy career id, or D1 player id.
    """
    from app.intl_model import player as f

    p = f(player)
    if not p:
        return {"error": f"no FIBA youth data for {player!r}"}
    lines = records(p["lines"][["season_year", "comp", "team_name", "games", "minutes", "points", "rebounds",
                                "assists", "pts40", "ts"]])
    club = records(p["club"][["season_name", "team_name", "games", "minutes", "points", "rebounds", "assists", "blocks",
                              "pts40", "ts", "ppp"]])
    return clean({"player": _round([p["player"]])[0], "page": player_url(p["player"]["career_id"]),
                  "fiba_lines": lines, "club_seasons": club,
                  "similar_past_players": _round(records(p["similar"]))})
