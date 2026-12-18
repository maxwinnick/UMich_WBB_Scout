"""Coaches tied to players by season, and what happens to a roster when the head coach changes.

* player_staff(): every player-season with that team-season's head coach (+ staff confidence), so any
  player's career reads as a list of coaches and any coach's history as a list of players.
* turnover(): for every team-season transition (y-1 -> y): who stayed, who transferred (and whether they
  followed the old head coach or a departing assistant), who left D1, who arrived (and whether they came
  with the new coach), plus minutes returning.
* style_shift(): change in pace, 3PA rate, FT rate, net rating and play-type mix from y-1 to y.
* changes(): head-coach changes (staff_seasons) joined to turnover + style shift, each compared with the
  same season's teams that kept their head coach (the baseline).

"Retention" = of last season's players who played D1 again, the share who stayed (independent of
eligibility, which graduation/pro departures would otherwise muddy).
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import data_version, views
from app.db import query_df

MIN_MINUTES = 50  # a player-season counts toward the roster with at least this many minutes


@lru_cache(maxsize=2)
def _hc(_v: float) -> pd.DataFrame:
    return query_df("SELECT team_id, season_year, hc_coach_id, hc_name, confidence, flags, source FROM staff_seasons")


def hc() -> pd.DataFrame:
    return _hc(data_version())


def _ps() -> pd.DataFrame:
    s = views().seasons
    cols = ["player_id", "name", "season_year", "team_id", "team_name", "minutes", "cis_pct", "offensive_role", "usage_proxy"]
    s = s[[c for c in cols if c in s]].dropna(subset=["team_id"])
    return s[s["minutes"].fillna(0) >= MIN_MINUTES]


@lru_cache(maxsize=2)
def _player_staff(_v: float) -> pd.DataFrame:
    ps = _ps()
    h = hc()
    return ps.merge(h[["team_id", "season_year", "hc_coach_id", "hc_name", "confidence"]], on=["team_id", "season_year"], how="left")


def player_staff() -> pd.DataFrame:
    return _player_staff(data_version())


@lru_cache(maxsize=2)
def _turnover(_v: float) -> pd.DataFrame:
    """One row per player on a team in y-1, with what happened in y (status), plus arrivals in y."""
    ps = _ps()
    prev = ps.rename(columns={"season_year": "prev_year", "team_id": "team_id"})
    nxt = ps[["player_id", "season_year", "team_id", "minutes", "cis_pct"]].rename(
        columns={"team_id": "next_team", "minutes": "next_minutes", "cis_pct": "next_cis_pct"})
    nxt["prev_year"] = nxt["season_year"] - 1
    out = prev.merge(nxt.drop(columns="season_year"), on=["player_id", "prev_year"], how="left")
    out["season_year"] = out["prev_year"] + 1
    out["status"] = np.where(out["next_team"].isna(), "left_d1",
                             np.where(out["next_team"] == out["team_id"], "stayed", "transferred"))
    # who followed a coach: the old HC (or any on-court assistant) made the same team move that offseason
    mv = query_df("""SELECT m.coach_id, m.season_year, m.from_team, m.to_team, m.from_title FROM coach_moves m
                     WHERE m.from_team IS NOT NULL AND m.to_team IS NOT NULL AND m.from_team <> m.to_team
                       AND m.from_title IN ('HC', 'AHC', 'AC')""")
    tr = out[out["status"] == "transferred"]
    f = tr.merge(mv, left_on=["team_id", "next_team", "season_year"], right_on=["from_team", "to_team", "season_year"])
    f = f.sort_values("from_title", key=lambda s: s.map({"HC": 0, "AHC": 1, "AC": 2})).drop_duplicates(["player_id", "season_year"])
    out = out.merge(f[["player_id", "season_year", "coach_id", "from_title"]].rename(
        columns={"coach_id": "followed_coach", "from_title": "followed_title"}), on=["player_id", "season_year"], how="left")
    return out


def turnover() -> pd.DataFrame:
    return _turnover(data_version())


@lru_cache(maxsize=2)
def _arrivals(_v: float) -> pd.DataFrame:
    """Players on a team in y who weren't on it in y-1: transfer (from team) or new to D1; `with_coach`
    when a coach on this staff in y was on the player's previous team's staff in y-1."""
    ps = _ps()
    prev = ps[["player_id", "season_year", "team_id"]].rename(columns={"team_id": "prev_team"})
    prev["season_year"] += 1
    a = ps.merge(prev, on=["player_id", "season_year"], how="left")
    a = a[a["prev_team"] != a["team_id"]].copy()
    a["kind"] = np.where(a["prev_team"].isna(), "new_to_d1", "transfer_in")
    st = query_df("""SELECT team_id, season_year, coach_id, title_norm FROM staff_resolved
                     WHERE coach_id IS NOT NULL AND title_norm IN ('HC','AHC','AC')""")
    here = st.rename(columns={"title_norm": "title_here"})
    there = st[["team_id", "season_year", "coach_id"]].rename(columns={"team_id": "prev_team"})
    there["season_year"] += 1
    w = a[a["kind"] == "transfer_in"].merge(here, on=["team_id", "season_year"]).merge(there, on=["prev_team", "season_year", "coach_id"])
    w = w.sort_values("title_here", key=lambda s: s.map({"HC": 0, "AHC": 1, "AC": 2})).drop_duplicates(["player_id", "season_year"])
    a = a.merge(w[["player_id", "season_year", "coach_id", "title_here"]].rename(
        columns={"coach_id": "with_coach", "title_here": "with_title"}), on=["player_id", "season_year"], how="left")
    return a


def arrivals() -> pd.DataFrame:
    return _arrivals(data_version())


@lru_cache(maxsize=2)
def _team_turnover(_v: float) -> pd.DataFrame:
    """Per team-season y: retention, minutes returning, transfers out/in, followers."""
    t = turnover()
    g = t.groupby(["team_id", "season_year"])
    agg = g.agg(prev_players=("player_id", "nunique"),
                stayed=("status", lambda s: int((s == "stayed").sum())),
                transferred=("status", lambda s: int((s == "transferred").sum())),
                left_d1=("status", lambda s: int((s == "left_d1").sum())),
                followed_old=("followed_coach", lambda s: int(s.notna().sum()))).reset_index()
    mins = t.assign(ret=np.where(t["status"] == "stayed", t["minutes"], 0)).groupby(["team_id", "season_year"]).agg(
        ret_min=("ret", "sum"), tot_min=("minutes", "sum")).reset_index()
    agg = agg.merge(mins, on=["team_id", "season_year"])
    agg["minutes_returning"] = agg["ret_min"] / agg["tot_min"].replace(0, np.nan)
    agg["retention"] = agg["stayed"] / (agg["stayed"] + agg["transferred"]).replace(0, np.nan)
    a = arrivals()
    ai = a.groupby(["team_id", "season_year"]).agg(
        transfers_in=("kind", lambda s: int((s == "transfer_in").sum())),
        new_to_d1=("kind", lambda s: int((s == "new_to_d1").sum())),
        came_with_coach=("with_coach", lambda s: int(s.notna().sum()))).reset_index()
    return agg.merge(ai, on=["team_id", "season_year"], how="outer").drop(columns=["ret_min", "tot_min"])


def team_turnover() -> pd.DataFrame:
    return _team_turnover(data_version())


STYLE = [("pace", "Pace"), ("three_rate", "3PA rate"), ("ft_rate", "FT rate"), ("net_ppp", "Net rating")]


@lru_cache(maxsize=2)
def _style_shift(_v: float) -> pd.DataFrame:
    """Per team-season y: change in style metrics from y-1, and how much of the play-type mix moved."""
    from app.teams import team_style_frame, team_summary

    sm = team_summary()
    if sm.empty:
        return pd.DataFrame()
    cols = ["team_id", "season_year"] + [c for c, _ in STYLE]
    a = sm[cols].copy()
    b = a.copy()
    b["season_year"] += 1
    d = a.merge(b, on=["team_id", "season_year"], suffixes=("", "_prev"))
    for c, _ in STYLE:
        d[f"d_{c}"] = d[c] - d[f"{c}_prev"]
    tpt = team_style_frame()
    off = tpt[~tpt["defensive"]].pivot_table(index=["team_id", "season_year"], columns="play_type", values="time_pct").fillna(0)
    prev = off.copy()
    prev.index = pd.MultiIndex.from_tuples([(t, y + 1) for t, y in prev.index], names=off.index.names)
    common = off.index.intersection(prev.index)
    mix = (off.loc[common] - prev.loc[common]).abs().sum(axis=1) / 2  # % of possessions re-allocated
    d = d.merge(mix.rename("mix_shift").reset_index(), on=["team_id", "season_year"], how="left")
    # per play type change, kept long for the UI
    return d


def style_shift() -> pd.DataFrame:
    return _style_shift(data_version())


def play_type_shift(team_id: str, season_year: int) -> list[dict]:
    from app.teams import team_style_frame

    tpt = team_style_frame()
    off = tpt[(~tpt["defensive"]) & (tpt["team_id"] == team_id) & tpt["season_year"].isin([season_year - 1, season_year])]
    if off.empty:
        return []
    p = off.pivot_table(index="play_type", columns="season_year", values="time_pct").fillna(0)
    if season_year - 1 not in p or season_year not in p:
        return []
    p["delta"] = p[season_year] - p[season_year - 1]
    p = p.reindex(p["delta"].abs().sort_values(ascending=False).index)
    return [{"play_type": k, "before": round(float(r[season_year - 1]), 1), "after": round(float(r[season_year]), 1),
             "delta": round(float(r["delta"]), 1)} for k, r in p.head(8).iterrows()]


@lru_cache(maxsize=2)
def _changes(_v: float) -> pd.DataFrame:
    """Every team-season, flagged `hc_change`, with turnover + style shift and the same-season baseline
    (mean over teams that kept their head coach) for comparison."""
    h = hc()
    p = h[["team_id", "season_year", "hc_coach_id", "hc_name", "confidence"]].copy()
    p["season_year"] += 1
    d = h.merge(p, on=["team_id", "season_year"], suffixes=("", "_prev"))
    d = d.dropna(subset=["hc_coach_id", "hc_coach_id_prev"])
    d["hc_change"] = d["hc_coach_id"] != d["hc_coach_id_prev"]
    d["change_confidence"] = d[["confidence", "confidence_prev"]].min(axis=1)
    d = d.merge(team_turnover(), on=["team_id", "season_year"], how="left").merge(style_shift(), on=["team_id", "season_year"], how="left")
    # where the old head coach went / where the new one came from
    mv = query_df("SELECT coach_id, season_year, from_team, to_team, to_title, kind FROM coach_moves")
    old = mv.rename(columns={"coach_id": "hc_coach_id_prev", "to_team": "old_hc_to", "to_title": "old_hc_to_title"})
    d = d.merge(old[["hc_coach_id_prev", "season_year", "from_team", "old_hc_to", "old_hc_to_title"]],
                left_on=["hc_coach_id_prev", "season_year", "team_id"], right_on=["hc_coach_id_prev", "season_year", "from_team"],
                how="left").drop(columns="from_team")
    new = mv.rename(columns={"coach_id": "hc_coach_id", "from_team": "new_hc_from", "kind": "new_hc_kind"})
    d = d.merge(new[["hc_coach_id", "season_year", "to_team", "new_hc_from", "new_hc_kind"]],
                left_on=["hc_coach_id", "season_year", "team_id"], right_on=["hc_coach_id", "season_year", "to_team"],
                how="left").drop(columns="to_team")
    d = d.drop_duplicates(["team_id", "season_year"])
    metrics = ["retention", "minutes_returning", "transferred", "transfers_in", "mix_shift", "d_pace", "d_three_rate", "d_net_ppp"]
    base = d[~d["hc_change"]].groupby("season_year")[metrics].mean().add_prefix("base_")
    absmix = d[~d["hc_change"]].groupby("season_year")["mix_shift"].quantile(0.9).rename("base_mix_p90")
    return d.merge(base, on="season_year", how="left").merge(absmix, on="season_year", how="left")


def changes() -> pd.DataFrame:
    return _changes(data_version())
