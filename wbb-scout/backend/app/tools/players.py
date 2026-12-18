"""AI Assistant / MCP tools: find a player, her seasons, court profile and comps."""

from __future__ import annotations

import pandas as pd

from app.api.util import clean, records
from app.tools import tool
from app.tools._fmt import fmt, player_url, plink, table, tlink


def _seasons(player_id: str) -> pd.DataFrame:
    from app.analytics import views

    s = views().seasons
    return s[s["player_id"] == player_id].sort_values("season_year")


def _intl_card(key: str) -> str:
    """The FIBA projection card when this id is an international player with no D1 seasons ('' otherwise)."""
    import json

    from app.tools.intl import project_international_player

    try:
        card = project_international_player(key)
    except Exception:  # noqa: BLE001 - the international tables are optional
        return ""
    if not isinstance(card, dict) or card.get("error"):
        return ""
    return ("\n\nShe IS in the international (FIBA) data, which is her profile in this database "
            "(same card as project_international_player):\n" + json.dumps(card, default=str))


def _intl_matches(query: str, skip_ids: set[str], limit: int) -> str:
    """FIBA players matching the name who have no D1 row above ('' when none)."""
    from app.search import intl_players

    hits = intl_players(query, limit, skip_ids)
    if not hits:
        return ""
    rows = [{"player": plink(h["name"], h["id"]), "id": h["id"], "detail": h["detail"]} for h in hits]
    return ("\n\nInternational (FIBA) players with this name and no D1 seasons. Each has a page; "
            "use project_international_player(id) for national-team and club lines and the D1 projection:\n"
            + table(rows, {"player": "Player", "id": "career id", "detail": "Country · latest FIBA event · status"}))


def _path_matches(query: str, skip_ids: set[str], limit: int) -> str:
    """Grassroots / high-school / WNBA players matching the name who have no D1 row above ('' when none)."""
    from app.search import intl_players, pathway_players

    skip = skip_ids | {h["id"] for h in intl_players(query, limit, skip_ids)}
    hits = pathway_players(query, limit, skip)
    if not hits:
        return ""
    rows = [{"player": plink(h["name"], h["id"]), "id": h["id"], "level": h["level"], "detail": h["detail"]} for h in hits]
    return ("\n\nPlayers with grassroots-circuit, high-school or WNBA lines and no D1 seasons here. Each has a page; "
            "use get_pathways(id) for her lines:\n"
            + table(rows, {"player": "Player", "id": "person id", "level": "Level", "detail": "Latest team · league · class"}))


@tool(read_only=True)
def search_players(query: str, season_year: int | None = None, limit: int = 10) -> str:
    """Find players by name (partial, case-insensitive, accents ignored). D1 players come with ids, teams, seasons and
    best CIS percentile; international (FIBA) players and grassroots / high-school / WNBA players with no D1 seasons
    are listed after them with their ids.

    Args:
        query: Name or part of a name, e.g. "Paige Bueckers" or "bueckers".
        season_year: Only players who played that season (spring year, 2026 = 2025-26).
        limit: Max players.
    """
    from app.analytics import views
    from app.search import name_match

    v = views()
    s = v.seasons
    hit = s[name_match(s["name"], query)]  # every word, any order, accents ignored
    if season_year:
        hit = s[s["player_id"].isin(hit.loc[hit["season_year"] == season_year, "player_id"])]
    if hit.empty:
        return f"No D1 player matching '{query}'" + (f" in {season_year}" if season_year else "") + \
            ". Try a shorter fragment, or find_recruits for high-school recruits without college data." + \
            _intl_matches(query, set(), limit) + _path_matches(query, set(), limit)
    g = hit.sort_values("season_year").groupby("player_id")
    rows = pd.DataFrame({"name": g["name"].last(), "team": g["team_name"].last(), "team_id": g["team_id"].last(),
                         "first": g["season_year"].min(), "last": g["season_year"].max(),
                         "best_cis_pct": g["cis_pct"].max(), "role": g["offensive_role"].last()}).reset_index()
    rec = v.recruits.dropna(subset=["synergy_player_id"]).drop_duplicates("synergy_player_id").set_index("synergy_player_id")
    rows["espn"] = rows["player_id"].map(lambda p: f"{int(rec.loc[p, 'class_year'])} #{int(rec.loc[p, 'rank'])}"
                                         if p in rec.index and pd.notna(rec.loc[p, "rank"]) else None)
    rows = rows.sort_values(["last", "best_cis_pct"], ascending=False).head(limit)
    out = [{**r, "player": plink(r["name"], r["player_id"]), "seasons": f"{r['first']}–{r['last']}",
            "team_l": tlink(r["team"], r["team_id"], int(r["last"]))} for r in rows.to_dict("records")]
    return table(out, {"player": "Player", "player_id": "id", "team_l": "Latest team", "seasons": "Seasons",
                       "role": "Role", "best_cis_pct": "Best CIS pct", "espn": "ESPN class/rank"}) + \
        _intl_matches(query, set(hit["player_id"]), limit) + _path_matches(query, set(hit["player_id"]), limit)


@tool(read_only=True)
def get_player(player_id: str, season_year: int | None = None) -> str:
    """Player profile: every season (CIS percentile, PPP, usage, role), recruiting info, transfers, top play types, and a
    shot-making / box-rate / defense summary for one season.

    Args:
        player_id: Person id from search_players (the id in /players/<id> links).
        season_year: Season for the play-type and deep summary (spring year). Defaults to her latest season.
    """
    from app.analytics import views
    from app.deep import player_deep

    v = views()
    s = _seasons(player_id)
    if s.empty:
        return f"No D1 seasons for id {player_id}." + (_intl_card(player_id) or " Use search_players to find the id.")
    name = s["name"].iloc[-1]
    y = season_year if season_year in set(s["season_year"]) else int(s["season_year"].iloc[-1])
    out = [f"## {name}  ({player_url(player_id)})"]

    rec = v.recruits[v.recruits["synergy_player_id"] == player_id]
    if not rec.empty:
        r = rec.iloc[0]
        out.append(f"**Recruit:** class {fmt(r['class_year'])}, ESPN #{fmt(r['rank'])} (grade {fmt(r.get('grade'))}), "
                   f"{fmt(r['position'])}, {fmt(r['height_in'])} in, {fmt(r['hometown'])}, "
                   f"AAU {fmt(r.get('aau_program'))} ({fmt(r.get('aau_circuit'))}). Outcome pct {fmt(r['outcome_pct'])}, "
                   f"expected {fmt(r['expected_pct'])}, value over rank {fmt(r['value_over_rank'])}, tier **{r['tier']}**.")
    rows = [{**x, "team": tlink(x["team_name"], x["team_id"], int(x["season_year"]))} for x in records(s)]
    out.append("### Seasons\n" + table(rows, {"season_year": "Season", "team": "Team", "conference": "Conf", "games": "G",
                                              "minutes": "Min", "points": "Pts", "ppp": "PPP", "usage_proxy": "Usage",
                                              "offensive_role": "Role", "wins_added": "Wins added", "cis_pct": "CIS pct"}))
    tr = v.transfers[v.transfers["player_id"] == player_id] if not v.transfers.empty else pd.DataFrame()
    if not tr.empty:
        out.append("### Transfers\n" + table(records(tr), {"cycle_year": "Cycle", "from_team": "From", "to_team": "To", "move": "Move",
                                                           "pre_cis_pct": "CIS before", "post_cis_pct": "CIS after", "outcome": "Outcome"}))
    sid = s.loc[s["season_year"] == y, "season_id"].iloc[0]
    pt = v.play_types[(v.play_types["player_id"] == player_id) & (v.play_types["season_id"] == sid)]
    off = pt[~pt["defensive"].astype(bool)].sort_values("time_pct", ascending=False).head(8)
    if not off.empty:
        out.append(f"### Offensive play types {y}\n" + table(records(off), {"play_type": "Play type", "time_pct": "% of poss",
                                                                           "possessions": "Poss", "ppp": "PPP", "ppp_rank": "PPP pct rank"}))
    d = clean(player_deep(player_id, y))
    if d.get("season_year"):
        sm = d["shot_making"]
        out.append(f"### Shot making {d['season_year']}\nFGA {sm['fga']}, points per shot {fmt(sm['pps'])}, "
                   f"expected (shot quality) {fmt(sm['xpps'])}, making over expected {fmt(sm['making'])}.")
        if d["rates"]:
            out.append(table(d["rates"], {"label": "Rate", "value": "Value", "pct": "D1 pct"}))
        dt = d["defense"]["total"]
        if dt:
            out.append(f"**Defense (as primary defender):** {dt['poss']} poss, {fmt(dt['ppp'])} PPP allowed vs D1 {fmt(dt['d1_ppp'])}, "
                       f"FG {fmt(dt['fg'])}, forced TOV rate {fmt(dt['tov'])}.")
        if d.get("projection"):
            p = d["projection"]
            out.append(f"**Synergy projection:** PPP {fmt(p.get('points_per_possession'))}, FG% {fmt(p.get('fg_percent'))}, "
                       f"shot quality {fmt(p.get('offensive_shot_quality'))}.")
    else:
        out.append("_No possession-event data for this player (deep summary unavailable)._")
    return "\n\n".join(out)


@tool(read_only=True)
def get_player_court(player_id: str, season_year: int | None = None) -> str:
    """Player shot profile from possession events: zones (FG%, share, vs D1), distance bins and situational splits.

    Args:
        player_id: Person id from search_players.
        season_year: Spring year; defaults to her latest season with events.
    """
    from app.deep import player_deep

    d = clean(player_deep(player_id, season_year))
    if not d.get("season_year"):
        return f"No shot / event data for player {player_id}."
    sm = d["shot_making"]
    out = [f"## Court profile {d['season_year']} ({player_url(player_id)})",
           f"FGA {sm['fga']}, PPS {fmt(sm['pps'])}, xPPS {fmt(sm['xpps'])}, making {fmt(sm['making'])}. Seasons with data: {d['seasons']}"]
    if d["zones"]:
        out.append("### Zones\n" + table(d["zones"], list(d["zones"][0].keys())))
    if d["bins"]:
        out.append("### Distance\n" + table(d["bins"], list(d["bins"][0].keys())))
    if d["splits"]:
        out.append("### Splits (small samples: interpret with care)\n" + table(d["splits"], list(d["splits"][0].keys())))
    return "\n\n".join(out)


@tool(read_only=True)
def get_player_comps(player_id: str, season_year: int | None = None) -> str:
    """Comparable players: historical comps (earlier seasons, with what happened next), current-season comps, and
    Synergy's own comps. Descriptive similarity, not a forecast.

    Args:
        player_id: Person id from search_players.
        season_year: Season to comp (spring year); defaults to her latest season.
    """
    from app.deep import statistical_comps, synergy_comps

    s = _seasons(player_id)
    if s.empty:
        return f"No player with id {player_id}."
    y = season_year or int(s["season_year"].iloc[-1])
    hist = clean(statistical_comps(player_id, y, historical=True))
    cur = clean(statistical_comps(player_id, y, k=8, historical=False))

    def rows(comps):
        return [{**c, "player": plink(c["name"], c["player_id"]),
                 "next": (f"{c['after']['seasons']} more seasons, best CIS {fmt(c['after']['best_cis_pct'])}"
                          f" (next: {c['after']['next_team']})") if c.get("after") else "—"} for c in comps]

    cols = {"player": "Comp", "team": "Team", "season_year": "Season", "role": "Role", "cis_pct": "CIS pct", "similarity": "Similarity"}
    out = [f"## Comps for {s['name'].iloc[-1]}, {y}"]
    out.append("### Historical (what happened next)\n" + table(rows(hist), {**cols, "next": "After"}) if hist
               else "_No historical comps (needs 200+ minutes that season)._")
    if cur:
        out.append("### Same season\n" + table(rows(cur), cols))
    try:
        syn = clean(synergy_comps(player_id, y))
    except Exception:  # noqa: BLE001 - syn_comps may not be ingested yet
        syn = []
    for cat in syn:
        out.append(f"### Synergy comps: {cat['category']}\n" +
                   table(cat["comps"], {"comp_name": "Comp", "comp_season": "Season", "comp_league": "League", "score": "Score"}))
    return "\n\n".join(out)
