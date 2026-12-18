"""AI Assistant / MCP tools: team rankings, breakdowns, court profile, pipeline and portal fits."""

from __future__ import annotations

from app.api.util import clean
from app.db import query_df
from app.tools import tool
from app.tools._fmt import fmt, latest_team_season, plink, table, team_url, tlink


@tool(read_only=True)
def list_teams(season_year: int | None = None, query: str | None = None, conference: str | None = None,
               limit: int = 40) -> str:
    """D1 teams for a season ranked by net rating, with offense/defense rank, pace, 3PA rate and style tags. Use `query` to find a team id by name.

    Args:
        season_year: Spring year (2026 = 2025-26). Defaults to the latest season.
        query: Part of a team name, e.g. "Iowa" or "Gamecocks".
        conference: Exact conference name, e.g. "SEC", "Big Ten".
        limit: Max teams.
    """
    from app.teams import list_teams as f

    y = season_year or latest_team_season()
    t = clean(f(y))
    if query:
        t = [r for r in t if query.lower() in r["full_name"].lower()]
    if conference:
        t = [r for r in t if (r["conference"] or "").lower() == conference.lower()]
    rows = [{**r, "team": tlink(r["full_name"], r["team_id"], y)} for r in t]
    return f"Teams {y} ({len(t)} matching, of {len(f(y))} D1):\n\n" + table(
        rows, {"team": "Team", "team_id": "id", "conference": "Conf", "net_rank": "Net rank", "off_rank": "Off rank",
               "def_rank": "Def rank", "net_ppp": "Net", "pace": "Pace", "three_rate": "3PA rate", "tags": "Style"}, limit)


@tool(read_only=True)
def get_team(team_id: str, season_year: int | None = None) -> str:
    """Team breakdown for a season: ratings and ranks, play-type style vs D1, roster with returning/leaving status,
    continuity, skill needs (what is walking out the door) and incoming players.

    Args:
        team_id: Synergy team id (from list_teams).
        season_year: Spring year; defaults to the latest season.
    """
    from app.teams import team_detail

    y = season_year or latest_team_season()
    try:
        d = clean(team_detail(team_id, y))
    except KeyError:
        return f"No team-season {team_id} / {y}. Use list_teams to find the id."
    t = d["team"]
    out = [f"## {t['name']} {y} ({t['conference']}) — {team_url(team_id, y)}",
           (f"Net rank {fmt(t['net_rank'])}/{t['n_teams']} (off {fmt(t['off_rank'])}, def {fmt(t['def_rank'])}); net {fmt(t['net_ppp'])}, "
           f"off {fmt(t['off_ppp'])}, def {fmt(t['def_ppp'])}. Pace {fmt(t['pace'])} ({fmt(t['pace_pct'])} pct), 3PA rate "
           f"{fmt(t['three_rate'])} ({fmt(t['three_rate_pct'])} pct), FT rate {fmt(t['ft_rate'])}. Style: {fmt(t['tags'])}."),
           (f"Continuity (share of minutes returning): {fmt(d['continuity'])}. "
           + ("Statuses are projections (season not finished / next season not loaded)." if d["projected"] else ""))]
    pt_cols = {"label": "Play type", "share": "% of poss", "d1_share": "D1 avg %", "ppp": "PPP", "d1_ppp": "D1 PPP", "eff_pct": "Eff pct"}
    out.append("### Offense mix\n" + table(d["offense"], pt_cols, 8))
    out.append("### Defense faced\n" + table(d["defense"], pt_cols, 6))
    roster = [{**r, "player": plink(r["name"], r["player_id"]), "exp_s": f"{r['exp']}{'+' if r['exp_unknown'] else ''}"}
              for r in d["roster"]]
    out.append("### Roster\n" + table(roster, {"player": "Player", "role": "Role", "minutes": "Min", "usage": "Usage",
                                                "ppp": "PPP", "cis_pct": "CIS pct", "exp_s": "Seasons", "status": "Status",
                                                "destination": "To"}, 18))
    if d["needs"]:
        out.append("### Needs (share of each skill leaving × style emphasis)\n" +
                   table(d["needs"], {"skill": "Skill", "lost_share": "Share lost", "emphasis": "Emphasis",
                                      "need_score": "Need", "who": "Biggest losses"}, 8))
    if d["incoming"]:
        inc = [{**r, "player": plink(r["name"], r.get("player_id"))} for r in d["incoming"]]
        out.append("### Incoming\n" + table(inc, {"player": "Player", "kind": "Kind", "from": "From", "role": "Role",
                                                   "espn_rank": "ESPN rank"}, 15))
    return "\n\n".join(out)


@tool(read_only=True)
def get_team_court(team_id: str, season_year: int | None = None) -> str:
    """Team possession-event profile: four factors vs D1, zone/press usage on defense, top lineups, player on/off, shot zones.

    Args:
        team_id: Synergy team id.
        season_year: Spring year; defaults to the latest season.
    """
    from app.deep import _season_id, team_deep

    y = season_year or latest_team_season()
    sid = _season_id(y)
    n = query_df("SELECT count(*) AS n FROM syn_events WHERE season_id = ? AND offense_id = ?", [sid, team_id])["n"].iloc[0]
    if not n:  # team_deep would start a Synergy pull here; tools stay read-only
        return f"No possession events loaded for team {team_id} in {y}. Run refresh_data or `wbb ingest-events --season-year {y}`."
    d = clean(team_deep(team_id, y))
    out = [f"## Court profile {y} — {team_url(team_id, y)}"]
    if d["factors"]:
        out.append("### Factors (pct = D1 percentile, higher is better)\n" +
                   table(d["factors"], {"label": "Factor", "off": "Off", "off_pct": "Off pct", "def": "Def allowed",
                                        "def_pct": "Def pct", "d1": "D1 avg"}))
    du = d["defense_usage"]
    out.append(f"Defense: zone on {fmt(du['zone_rate'])} of possessions ({fmt(du['zone_pct'])} pct), press "
               f"{fmt(du['press_rate'])} ({fmt(du['press_pct'])} pct).")
    if d["lineups"]:
        out.append("### Top lineups (offense only)\n" +
                   table([{**r, "players": ", ".join(r["players"])} for r in d["lineups"]],
                         {"players": "Lineup", "poss": "Poss", "ppp": "PPP", "efg": "eFG", "tov": "TOV rate"}, 8))
    if d["on_off"]:
        out.append("### On/off (offense PPP)\n" + table(d["on_off"], {"name": "Player", "on_poss": "On poss", "on_ppp": "On",
                                                                     "off_ppp": "Off", "diff": "Diff"}, 12))
    if d["zones_off"]:
        out.append("### Offensive shot zones\n" + table(d["zones_off"], list(d["zones_off"][0].keys())))
    return "\n\n".join(out)


@tool(read_only=True)
def get_team_pipeline(team_id: str) -> str:
    """Where a program's players come from: states, metros, countries, AAU circuits, HS recruiting classes, development
    (do its recruits beat their ranking?), and transfer pipelines in/out.

    Args:
        team_id: Synergy team id.
    """
    from app.pipelines import team_pipeline

    d = clean(team_pipeline(team_id))
    me = d["team"] or {}
    out = [f"## Pipeline: {me.get('name', team_id)} — {team_url(team_id)}",
           (f"{d['n_players']} players since 2019-20 ({d['known']} with known origin). In-state {fmt(d['in_state'])}, median "
           f"{fmt(d['median_miles'])} miles from home, international {fmt(d['intl_share'])}.")]
    if d["development"]:
        dv = d["development"]
        out.append(f"Development: ESPN-ranked signees average {fmt(dv['mean_value_over_rank'])} value over rank "
                   f"(n={dv['n']}; rank {fmt(dv['rank'])} of {fmt(dv['of'])} programs).")
    out.append("### By state\n" + table(d["by_state"], {"home_state": "State", "players": "Players", "stars": "Stars"}, 10))
    out.append("### By metro\n" + table(d["by_metro"], {"metro": "Metro", "players": "Players", "stars": "Stars"}, 10))
    if d["by_country"]:
        out.append("### International\n" + table(d["by_country"], {"country": "Country", "players": "Players"}, 8))
    out.append("### AAU circuits\n" + table(d["circuits"], {"aau_circuit": "Circuit", "players": "Players"}))
    if d["classes"]:
        out.append("### HS classes (ESPN-ranked signees)\n" + table(d["classes"], {"class_year": "Class", "signees": "Signees",
                   "avg_rank": "Avg rank", "best_rank": "Best", "avg_value": "Avg value over rank"}))
    tin = [{**r, "team_l": tlink(r["team"], r["team_id"])} for r in d["transfers_in"]]
    tout = [{**r, "team_l": tlink(r["team"], r["team_id"])} for r in d["transfers_out"]]
    out.append("### Transfers in from\n" + table(tin, {"team_l": "Team", "conference": "Conf", "players": "Players"}))
    out.append("### Transfers out to\n" + table(tout, {"team_l": "Team", "conference": "Conf", "players": "Players"}))
    return "\n\n".join(out)


@tool(read_only=True)
def get_portal_fits(team_id: str, season_year: int | None = None, available_only: bool = False, limit: int = 15) -> str:
    """Rank that cycle's transfer-portal players for a team's top needs (rule-based fit score blending need fit and CIS).

    Args:
        team_id: Synergy team id.
        season_year: Season whose roster losses define the needs (portal cycle = same spring year). Defaults to latest.
        available_only: Exclude players who already committed elsewhere.
        limit: Max players.
    """
    from app.teams import portal_fits

    y = season_year or latest_team_season()
    try:
        rows = clean(portal_fits(team_id, y, limit, available_only))
    except KeyError:
        return f"No team-season {team_id} / {y}."
    if not rows:
        return f"No portal fits for {team_id} in {y} (no significant needs, or no portal data for that cycle)."
    rows = [{**r, "player": plink(r["name"], r["player_id"])} for r in rows]
    return (f"Portal fits for {team_url(team_id, y)} ({y} cycle). Rule-based; ignores NIL and scheme beyond play types.\n\n" +
            table(rows, {"player": "Player", "from_team": "From", "from_conference": "Conf", "status": "Status",
                         "committed_to": "Committed to", "role": "Role", "cis_pct": "CIS pct", "fit": "Need fit",
                         "score": "Score", "fills": "Fills", "step_up": "Step up"}))
