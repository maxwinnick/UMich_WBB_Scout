"""Pull Synergy data into DuckDB.

Typical flow:
    wbb synergy-check                       # verify credentials, list leagues
    wbb ingest-synergy --league <id> --from-year 2020

Synergy quirks (verified against the College Women league, Oct 2026):
  * Team ``conference`` is the governing body ("NCAA Division I"); the actual
    conference (ACC, Big South, ...) is in ``division``.
  * /playerimpactstats and /teamadjustedstats require ``comparisonGroupId``
    (one per governing body, e.g. "NCAA DI").
  * Season boxscores carry no team, so a player's team comes from the impact
    rows, falling back to play-type rows.
  * League-level endpoints return every governing body (D1, D2, NAIA, CCAA...);
    we keep NCAA DI only.
"""

from __future__ import annotations

import re
from collections import defaultdict

import numpy as np
import pandas as pd
from rich import print

from app.db import connect, set_meta, upsert_df
from app.sources.synergy import SynergyClient

PLAY_TYPES = ["Iso", "PostUp", "PandRBallHandler", "PandRRollMan", "Cut", "Transition",
              "SpotUp", "OffensiveRebound", "OffScreen", "HandOff"]
D1_GROUP_NAME = "NCAA DI"
D1_BODY_NAME = "NCAA Division I"


def _season_year(name: str) -> int | None:
    """'2023-2024' -> 2024 (the spring year, matching how recruiting classes are labelled)."""
    years = [int(y) for y in re.findall(r"(?:19|20)\d{2}", name or "")]
    return max(years) if years else None


def _g(d: dict | None, *path, default=None):
    for p in path:
        if not isinstance(d, dict):
            return default
        d = d.get(p)
    return d if d is not None else default


def _team(t: dict | None) -> dict:
    """Normalise a Synergy TeamRef: real conference lives in `division`."""
    return {
        "team_id": _g(t, "id"), "team_name": _g(t, "fullName") or _g(t, "name"),
        "conference": _g(t, "division", "name"), "body": _g(t, "conference", "name"),
    }


def _usage(df: pd.DataFrame) -> pd.Series:
    """Share of team possessions used while on court.

    usage_i = poss_i / (team_poss * on_court_share_i), on_court_share_i = min_i / (team_min / 5)
    """
    grp = df.groupby(["team_id", "season_id"])
    team_poss = grp["possessions"].transform("sum")
    team_min = grp["minutes"].transform("sum")
    on_court = df["minutes"] / (team_min / 5)
    u = df["possessions"] / (team_poss * on_court)
    return u.replace([np.inf, -np.inf], np.nan).where(df["minutes"] >= 40).clip(0, 0.6).round(4)


def ingest_league(league_id: str, from_year: int = 2020, play_types: bool = True, to_year: int | None = None,
                  roles: bool = True) -> dict:
    syn = SynergyClient()
    counts: dict[str, int] = defaultdict(int)

    groups = {g.get("name"): g.get("id") for g in syn.comparison_groups(league_id)}
    cg = groups.get(D1_GROUP_NAME)
    if not cg:
        raise RuntimeError(f"No '{D1_GROUP_NAME}' comparison group; found {list(groups)}")

    seasons = [s for s in syn.seasons(league_id)
               if "-" in (s.get("name") or "") and from_year <= (_season_year(s.get("name")) or 0) <= (to_year or 9999)]
    teams = [t for t in syn.teams(league_id) if _g(t, "conference", "name") == D1_BODY_NAME]
    d1_body_id = _g(teams[0], "conference", "id") if teams else None

    with connect() as con:
        counts["seasons"] = upsert_df(con, "syn_seasons", pd.DataFrame([
            {"season_id": s["id"], "league_id": league_id, "name": s.get("name"), "year": _season_year(s.get("name"))}
            for s in seasons
        ]))
        counts["teams"] = upsert_df(con, "syn_teams", pd.DataFrame([
            {"team_id": t["id"], "name": t.get("name"), "full_name": t.get("fullName"),
             "conference": _g(t, "division", "name"), "division": _g(t, "conference", "name"), "league_id": league_id}
            for t in teams
        ]))

    for s in sorted(seasons, key=lambda s: s["name"]):
        sid, year = s["id"], _season_year(s.get("name"))
        print(f"[bold]{s['name']}[/bold]")

        impact = {_g(r, "player", "id"): r for r in syn.player_impact_stats(sid, comparisonGroupId=cg)}
        team_of = {pid: _team(r.get("team")) for pid, r in impact.items()}
        print(f"  impact: {len(impact)} D1 players")

        pt_rows = []
        if play_types:
            for pt in PLAY_TYPES:
                for r in syn.player_play_type_stats(sid, play_type=pt, defensive=False):
                    tm = _team(r.get("team"))
                    if tm["body"] != D1_BODY_NAME:
                        continue
                    pid = _g(r, "player", "id")
                    team_of.setdefault(pid, tm)
                    st = r.get("stats") or {}
                    pt_rows.append({
                        "player_id": pid, "season_id": sid, "play_type": pt, "defensive": False,
                        "possessions": st.get("possessions"), "ppp": st.get("ppp"),
                        "time_pct": None if st.get("timePercent") is None else round(st["timePercent"] * 100, 2),
                        "ppp_rank": st.get("pppRank"),
                    })
            print(f"  play types: {len(pt_rows)} rows")

        rows = []
        for b in syn.season_player_boxscores(sid, conferenceId=d1_body_id):
            pid = _g(b, "player", "id")
            tm = team_of.get(pid)
            if not tm:  # not a D1 player this season
                continue
            imp = impact.get(pid, {})
            rows.append({
                "player_id": pid, "season_id": sid, "season_year": year, "name": _g(b, "player", "name"),
                "team_id": tm["team_id"], "team_name": tm["team_name"], "conference": tm["conference"],
                "games": b.get("gamesPlayed"), "minutes": round((b.get("secondsPlayed") or 0) / 60, 1),
                "possessions": b.get("possessions"), "points": b.get("points"), "ppp": b.get("ppp"),
                "shot_quality": b.get("averageShotQuality"), "shot_making": b.get("shotMaking"),
                "off_reb": b.get("offReb"), "def_reb": b.get("defReb"), "assists": b.get("assists"),
                "blocks": b.get("blocks"), "steals": b.get("steals"), "turnovers": b.get("turnovers"),
                "impact": imp.get("synergyPlayerImpact"), "off_impact": imp.get("offensiveImpact"),
                "def_impact": imp.get("defensiveImpact"), "wins_added": imp.get("winsAdded"),
            })
        ps = pd.DataFrame(rows)
        if not ps.empty:
            ps["usage_proxy"] = _usage(ps)
        print(f"  player seasons: {len(ps)}")

        team_rows = [{"team_id": _g(t, "team", "id"), "season_id": sid, "net_ppp": t.get("netPointsPerPossession"),
                      "off_ppp": t.get("offensivePointsPerPossession"), "def_ppp": t.get("defensivePointsPerPossession")}
                     for t in syn.team_adjusted_stats(sid, comparisonGroupId=cg)]

        tr_rows = []
        for t in syn.transfer_statuses(sid):
            cur, new = _team(t.get("currentTeam")), _team(t.get("newTeam"))
            if cur["body"] != D1_BODY_NAME and new["body"] != D1_BODY_NAME:
                continue
            m = t.get("measurables") or {}
            tr_rows.append({
                "source": "synergy", "cycle_year": year, "name": _g(t, "player", "name"),
                "position": m.get("position"), "height_in": m.get("height"), "eligibility": m.get("eligibilityYear"),
                "from_team": cur["team_name"], "from_conference": cur["conference"],
                "to_team": new["team_name"], "to_conference": new["conference"],
                "status": t.get("status"), "synergy_player_id": _g(t, "player", "id"),
            })

        with connect() as con:  # short-lived write so the API can keep reading between seasons
            counts["player_seasons"] += upsert_df(con, "syn_player_seasons", ps)
            if pt_rows:
                counts["play_types"] += upsert_df(con, "syn_play_types", pd.DataFrame(pt_rows).drop_duplicates(
                    ["player_id", "season_id", "play_type", "defensive"]))
            counts["team_seasons"] += upsert_df(con, "syn_team_seasons", pd.DataFrame(team_rows).dropna(subset=["team_id"]))
            if tr_rows:
                tr_df = pd.DataFrame(tr_rows)
                tr_df["from_team"] = tr_df["from_team"].fillna("Unknown")  # part of the primary key
                counts["transfers"] += upsert_df(con, "transfers", tr_df.dropna(subset=["name"]).drop_duplicates(
                    ["source", "cycle_year", "name", "from_team"]))
        print(f"  team seasons: {len(team_rows)} · transfer statuses: {len(tr_rows)}")

    if roles:
        counts["roles"] = ingest_roles(league_id)
    with connect() as con:
        set_meta(con, "synergy_last_ingest", pd.Timestamp.utcnow().isoformat())
    return dict(counts)


def ingest_roles(league_id: str) -> int:
    """Synergy offensive roles -> syn_player_seasons.offensive_role.

    Fetched per D1 team (~0.1 s/call) — the league-wide listing is ~150k rows at ~9 s/page.
    Each season carries one role per competition; we keep the whole-season ':ALL' one.
    """
    from app.db import query_df

    syn = SynergyClient()
    team_ids = query_df("SELECT team_id FROM syn_teams WHERE league_id = ?", [league_id])["team_id"].tolist()
    best: dict[tuple[str, str], tuple[int, str]] = {}
    for tid in team_ids:
        for r in syn.player_roles(league_id, teamId=tid):
            pid = _g(r, "player", "id")
            for sr in r.get("offensiveRoles") or []:
                role = sr.get("offensiveRole")
                if not role or role in ("Unknown", "NotEnoughData"):
                    continue
                prio = 0 if str(sr.get("competitionDefinitionKey", "")).endswith(":ALL") else 1
                key = (pid, sr.get("seasonId"))
                if key not in best or prio < best[key][0]:
                    best[key] = (prio, role)
    if not best:
        return 0
    df = pd.DataFrame([{"player_id": k[0], "season_id": k[1], "offensive_role": v[1]} for k, v in best.items()])
    with connect() as con:
        con.register("_roles", df)
        con.execute("""UPDATE syn_player_seasons p SET offensive_role = r.offensive_role
                       FROM _roles r WHERE p.player_id = r.player_id AND p.season_id = r.season_id""")
        n = con.execute("SELECT count(*) FROM syn_player_seasons WHERE offensive_role IS NOT NULL AND player_id NOT LIKE 'demo-%'").fetchone()[0]
    print(f"roles: {len(df)} fetched from {len(team_ids)} teams, {n} player-seasons tagged")
    return int(n)
