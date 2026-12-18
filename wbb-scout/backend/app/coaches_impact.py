"""Coaches -> outcomes: transfer pull, recruit-follow, player development, staff continuity.

All cached per data version (same pattern as analytics.views()). Built on staff_resolved (coach_id
per team-season) and views().seasons (person-level player seasons with cis_pct).
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import data_version, views
from app.db import query_df

ON_COURT = ("HC", "AHC", "AC", "DPD")  # staff whose presence plausibly pulls players


@lru_cache(maxsize=2)
def _staff(_v: float) -> pd.DataFrame:
    return query_df("""SELECT team_id, season_year, coach_id, name, title, title_norm, is_recruiting
                       FROM staff_resolved WHERE coach_id IS NOT NULL""")


def staff() -> pd.DataFrame:
    return _staff(data_version())


@lru_cache(maxsize=2)
def _teams(_v: float) -> pd.DataFrame:
    """team_id -> name, conference, logo, colors, campus lat/lon (ESPN branding when matched)."""
    try:
        from app.pipelines import team_geo

        t = team_geo()
        t = t.rename(columns={"full_name": "name", "campus_lat": "lat", "campus_lon": "lon"})
        keep = [c for c in ("team_id", "name", "conference", "logo", "color", "alt_color", "abbreviation", "lat", "lon")
                if c in t]
        return t[keep].drop_duplicates("team_id")
    except Exception:  # noqa: BLE001 - branding is optional; names always work
        return query_df("SELECT team_id, full_name AS name, conference FROM syn_teams WHERE league_id <> 'demo'")


def teams() -> pd.DataFrame:
    return _teams(data_version())


def _player_seasons() -> pd.DataFrame:
    s = views().seasons
    cols = [c for c in ("player_id", "name", "season_year", "team_id", "team_name", "cis_pct", "minutes") if c in s]
    return s[cols].dropna(subset=["team_id"])


@lru_cache(maxsize=2)
def _followers(_v: float) -> pd.DataFrame:
    """Players who changed schools the same offseason a coach from their staff made the same move.

    One row per (player, move, coach)."""
    ps = _player_seasons().sort_values("season_year")
    nxt = ps.copy()
    nxt["season_year"] -= 1
    mv = ps.merge(nxt[["player_id", "season_year", "team_id"]], on=["player_id", "season_year"], suffixes=("", "_next"))
    mv = mv[mv["team_id"] != mv["team_id_next"]]
    if mv.empty:
        return pd.DataFrame()
    st = staff()
    st = st[st["title_norm"].isin(ON_COURT)]
    a = st[["team_id", "season_year", "coach_id", "title_norm"]].rename(columns={"title_norm": "title_from"})
    b = st[["team_id", "season_year", "coach_id", "title_norm"]].rename(
        columns={"team_id": "team_id_next", "title_norm": "title_to"})
    b = b.assign(season_year=b["season_year"] - 1)
    m = mv.merge(a, on=["team_id", "season_year"]).merge(b, on=["team_id_next", "season_year", "coach_id"])
    m["season_year"] = m["season_year"] + 1  # first season at the new school
    return m.rename(columns={"team_id": "from_team", "team_id_next": "to_team"})


def followers() -> pd.DataFrame:
    return _followers(data_version())


@lru_cache(maxsize=2)
def _recruit_follow(_v: float) -> pd.DataFrame:
    """Recruits whose first college team differs from their commitment, where a coach moved from the
    committed school to the new one that offseason (decommit/flip that followed a coach)."""
    from app.etl.matching import norm_school, same_school

    v = views()
    rec = v.recruits
    if rec is None or rec.empty or "committed_school" not in rec:
        return pd.DataFrame()
    pid = "synergy_player_id" if "synergy_player_id" in rec else "player_id"
    r = rec.dropna(subset=[pid, "committed_school"])[[pid, "name", "class_year", "committed_school"]]
    ps = _player_seasons()
    first = ps.sort_values("season_year").drop_duplicates("player_id")[["player_id", "season_year", "team_id"]]
    r = r.merge(first, left_on=pid, right_on="player_id")
    tm = teams()[["team_id", "name"]].rename(columns={"team_id": "c_team", "name": "c_name"})
    names = {n: norm_school(n) for n in tm["c_name"].dropna()}
    cache: dict[str, str | None] = {}

    def resolve(school: str) -> str | None:
        if school not in cache:
            ns = norm_school(school)
            hit = [n for n, k in names.items() if same_school(ns, n) or k == ns]
            cache[school] = tm.loc[tm["c_name"] == hit[0], "c_team"].iloc[0] if len(hit) == 1 else None
        return cache[school]

    r["committed_team"] = r["committed_school"].map(resolve)
    r = r.dropna(subset=["committed_team"])
    r = r[r["committed_team"] != r["team_id"]]
    cm = query_df("SELECT coach_id, season_year, from_team, to_team, to_title FROM coach_moves WHERE from_team IS NOT NULL "
                  "AND to_team IS NOT NULL AND from_team <> to_team AND to_title IN ('HC', 'AHC', 'AC', 'DPD')")
    m = r.merge(cm, left_on=["committed_team", "team_id", "season_year"], right_on=["from_team", "to_team", "season_year"])
    return m[["player_id", "name", "class_year", "committed_school", "committed_team", "team_id", "season_year",
              "coach_id", "to_title"]]


def recruit_follow() -> pd.DataFrame:
    return _recruit_follow(data_version())


@lru_cache(maxsize=2)
def _development(_v: float) -> pd.DataFrame:
    """Per head coach: returning players' year-over-year CIS-percentile change minus the league average
    change that year (positive = players improved more than typical under this staff)."""
    ps = _player_seasons().dropna(subset=["cis_pct"])
    nxt = ps[["player_id", "season_year", "team_id", "cis_pct"]].copy()
    nxt["season_year"] -= 1
    r = ps.merge(nxt, on=["player_id", "season_year", "team_id"], suffixes=("", "_next"))
    if r.empty:
        return pd.DataFrame(columns=["coach_id", "dev_score", "dev_n"])
    r["delta"] = r["cis_pct_next"] - r["cis_pct"]
    r["rel"] = r["delta"] - r.groupby("season_year")["delta"].transform("mean")
    hc = staff()
    hc = hc[hc["title_norm"] == "HC"][["team_id", "season_year", "coach_id"]]
    hc = hc.assign(season_year=hc["season_year"] - 1)  # development measured into the HC's season
    m = r.merge(hc, on=["team_id", "season_year"])
    out = m.groupby("coach_id").agg(dev_score=("rel", "mean"), dev_n=("rel", "size")).reset_index()
    return out


def development() -> pd.DataFrame:
    return _development(data_version())


def continuity(team_id: str) -> list[dict]:
    """Per season: share of last season's on-court staff retained, and the team's net-rating change."""
    st = staff()
    st = st[(st["team_id"] == team_id) & st["title_norm"].isin(ON_COURT)]
    by = st.groupby("season_year")["coach_id"].agg(set).sort_index()
    rat = query_df("""SELECT ss.year AS season_year, ts.net_ppp FROM syn_team_seasons ts JOIN syn_seasons ss USING (season_id)
                      WHERE ts.team_id = ?""", [team_id]).set_index("season_year")["net_ppp"]
    out = []
    years = list(by.index)
    for y in years:
        prev = by.get(y - 1)
        cur = by[y]
        out.append({"season_year": int(y), "staff": len(cur),
                    "retained_pct": round(100 * len(cur & prev) / len(prev), 1) if prev else None,
                    "new": len(cur - prev) if prev else None,
                    "net_ppp": None if y not in rat or pd.isna(rat[y]) else round(float(rat[y]), 3),
                    "net_change": None if (y not in rat or (y - 1) not in rat) else
                    round(float(rat[y] - rat[y - 1]), 3)})
    return out


def coach_impact(coach_id: str) -> dict:
    f = followers()
    f = f[f["coach_id"] == coach_id] if not f.empty else f
    rf = recruit_follow()
    rf = rf[rf["coach_id"] == coach_id] if not rf.empty else rf
    dv = development()
    d = dv[dv["coach_id"] == coach_id]
    tn = teams().set_index("team_id")["name"].to_dict()

    def rows(df, cols):
        if df.empty:
            return []
        out = df[cols].copy()
        for c in ("from_team", "to_team", "team_id", "committed_team"):
            if c in out:
                out[c + "_name"] = out[c].map(tn)
        return out.replace({np.nan: None}).to_dict("records")

    return {
        "transfer_pull": rows(f.sort_values("season_year"), ["player_id", "name", "season_year", "from_team", "to_team",
                                                             "title_to", "cis_pct"]) if not f.empty else [],
        "recruit_follow": rows(rf, ["player_id", "name", "class_year", "committed_school", "team_id", "season_year"]),
        "development": None if d.empty else {"score": round(float(d["dev_score"].iloc[0]), 2), "n": int(d["dev_n"].iloc[0])},
    }


def leaderboard(limit: int = 50) -> pd.DataFrame:
    """Coaches ranked by players who followed them to a new school (transfers + flipped recruits)."""
    f = followers()
    pull = (f.groupby("coach_id").agg(followers=("player_id", "nunique")).reset_index()
            if not f.empty else pd.DataFrame(columns=["coach_id", "followers"]))
    rf = recruit_follow()
    rec = (rf.groupby("coach_id")["player_id"].nunique().rename("recruit_follows").reset_index()
           if not rf.empty else pd.DataFrame(columns=["coach_id", "recruit_follows"]))
    c = query_df("SELECT coach_id, name, current_team_id, current_title_norm, head_coach_years FROM coaches")
    out = c.merge(pull, on="coach_id", how="left").merge(rec, on="coach_id", how="left").merge(
        development(), on="coach_id", how="left")
    for col in ("followers", "recruit_follows"):
        out[col] = out[col].fillna(0).astype(int)
    out = out[(out["followers"] > 0) | (out["recruit_follows"] > 0) | out["dev_score"].notna()]
    out["score"] = out["followers"] + out["recruit_follows"]
    return out.sort_values(["score", "dev_score"], ascending=False).head(limit)
