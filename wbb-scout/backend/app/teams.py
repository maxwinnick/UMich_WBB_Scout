"""Team breakdowns: how a team plays, who it loses, what it needs, and who fits.

Everything is keyed on (team_id, season_year). "Next season" questions (who left, who
arrived) are answered with real data when season_year+1 is loaded, and projected from
portal statuses + years of D1 experience for the latest season.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import POWER, views
from app.db import query_df
from app.etl.matching import norm_school, same_school

MIN_MINUTES = 150

# Skill buckets: play types they draw from, or a box-score stat (per-minute rate)
BUCKETS: dict[str, dict] = {
    "Primary ball handling": {"play_types": ["PandRBallHandler", "Iso"]},
    "Spot-up shooting": {"play_types": ["SpotUp", "OffScreen"]},
    "Post scoring": {"play_types": ["PostUp"]},
    "Rim running / finishing": {"play_types": ["PandRRollMan", "Cut"]},
    "Transition scoring": {"play_types": ["Transition"]},
    "Off-ball movement": {"play_types": ["HandOff", "OffScreen", "Cut"]},
    "Rebounding": {"stat": "rebounds"},
    "Rim protection": {"stat": "blocks"},
    "Playmaking": {"stat": "assists"},
    "Ball pressure": {"stat": "steals"},
}

PT_LABEL = {"Iso": "Isolation", "PostUp": "Post-up", "PandRBallHandler": "P&R ball handler",
            "PandRRollMan": "P&R roll man", "Cut": "Cut", "Transition": "Transition", "SpotUp": "Spot-up",
            "OffensiveRebound": "Putbacks", "OffScreen": "Off screen", "HandOff": "Hand-off"}


def _pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True) * 100


# ---------------------------------------------------------------------------
# Team style (team play-type data)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _team_style_all(_stamp: float) -> pd.DataFrame:
    tpt = query_df("""SELECT t.*, s.year AS season_year FROM syn_team_play_types t
                      JOIN syn_seasons s USING (season_id)""")
    if tpt.empty:
        return tpt
    # percentile of frequency and efficiency among D1 teams, per season / play type / side
    grp = tpt.groupby(["season_year", "play_type", "defensive"])
    tpt["freq_pct"] = grp["time_pct"].rank(pct=True) * 100
    # offense: high PPP good; defense: low PPP allowed good
    tpt["eff_pct"] = grp["ppp"].rank(pct=True) * 100
    tpt.loc[tpt["defensive"], "eff_pct"] = 100 - tpt.loc[tpt["defensive"], "eff_pct"]
    return tpt


def _stamp() -> float:
    from app.analytics import data_version
    return data_version()


def team_style_frame() -> pd.DataFrame:
    return _team_style_all(_stamp())


@lru_cache(maxsize=4)
def _team_summary_all(_stamp: float) -> pd.DataFrame:
    """One row per D1 team-season: pace, 3PA rate, efficiency, style tags."""
    tpt = team_style_frame()
    if tpt.empty:
        return pd.DataFrame()
    off = tpt[~tpt["defensive"]]
    agg = off.groupby(["team_id", "season_year"]).agg(
        games=("games", "max"), poss=("possessions", "sum"), share=("time_pct", "sum"),
        points=("points", "sum"), fga=("fga", "sum"), fg3a=("fg3a", "sum"), fta=("fta", "sum")).reset_index()
    agg["total_poss"] = agg["poss"] / (agg["share"].clip(lower=50) / 100)  # play types cover ~90-95% of possessions
    agg["pace"] = agg["total_poss"] / agg["games"].replace(0, np.nan)
    agg["three_rate"] = agg["fg3a"] / agg["fga"].replace(0, np.nan)
    agg["ft_rate"] = agg["fta"] / agg["fga"].replace(0, np.nan)
    agg["off_ppp_pt"] = agg["points"] / agg["poss"].replace(0, np.nan)
    for c in ("pace", "three_rate", "ft_rate"):
        agg[f"{c}_pct"] = agg.groupby("season_year")[c].rank(pct=True) * 100

    ts = query_df("""SELECT t.team_id, s.year AS season_year, t.net_ppp, t.off_ppp, t.def_ppp
                     FROM syn_team_seasons t JOIN syn_seasons s USING (season_id)""")
    teams = query_df("SELECT team_id, full_name, conference FROM syn_teams WHERE league_id <> 'demo'")
    df = agg.merge(ts, on=["team_id", "season_year"], how="left").merge(teams, on="team_id", how="left")
    df["net_rank"] = df.groupby("season_year")["net_ppp"].rank(ascending=False, method="min")
    df["off_rank"] = df.groupby("season_year")["off_ppp"].rank(ascending=False, method="min")
    df["def_rank"] = df.groupby("season_year")["def_ppp"].rank(ascending=True, method="min")

    freq = off.pivot_table(index=["team_id", "season_year"], columns="play_type", values="freq_pct").reset_index()
    df = df.merge(freq, on=["team_id", "season_year"], how="left")
    df["tags"] = df.apply(_tags, axis=1)
    return df


def _tags(r: pd.Series) -> list[str]:
    def g(k: str) -> float:
        v = r.get(k)
        return v if pd.notna(v) else 50

    rules = [
        (g("pace_pct") >= 75, "Up-tempo"),
        (g("pace_pct") <= 25, "Deliberate pace"),
        (g("PandRBallHandler") >= 75, "Pick-and-roll heavy"),
        (g("PostUp") >= 75, "Post-centric"),
        (g("three_rate_pct") >= 75, "Three-point volume"),
        (g("three_rate_pct") <= 25, "Paint-first"),
        (g("Transition") >= 75, "Transition attack"),
        (np.mean([g("Cut"), g("OffScreen"), g("HandOff")]) >= 70, "Motion / off-ball"),
        (g("Iso") >= 80, "Isolation creators"),
        (g("OffensiveRebound") >= 75, "Crashes the glass"),
        (g("ft_rate_pct") >= 75, "Attacks the rim (FT rate)"),
        (pd.notna(r.get("def_rank")) and r["def_rank"] <= 40, "Elite defense"),
        (pd.notna(r.get("off_rank")) and r["off_rank"] <= 40, "Elite offense"),
    ]
    return [label for ok, label in rules if ok]


def team_summary() -> pd.DataFrame:
    return _team_summary_all(_stamp())


# ---------------------------------------------------------------------------
# Player skill buckets (for roster losses and portal fits)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _player_buckets_all(_stamp: float) -> pd.DataFrame:
    v = views()
    s, pt = v.seasons, v.play_types
    pt = pt.merge(s[["player_id", "season_id", "season_year"]].drop_duplicates(), on=["player_id", "season_id"])
    wide = pt.pivot_table(index=["player_id", "season_year"], columns="play_type", values="possessions", aggfunc="sum").fillna(0)
    ppp = pt.assign(pts=pt["possessions"] * pt["ppp"].fillna(0)).pivot_table(
        index=["player_id", "season_year"], columns="play_type", values="pts", aggfunc="sum").fillna(0)
    b = s.set_index(["player_id", "season_year"])[
        ["name", "team_id", "team_name", "conference", "minutes", "possessions", "ppp", "usage_proxy", "cis_pct",
         "offensive_role", "off_reb", "def_reb", "blocks", "assists", "steals", "height_in"]].copy()
    b = b[~b.index.duplicated()]
    b["rebounds"] = b["off_reb"].fillna(0) + b["def_reb"].fillna(0)
    for name, spec in BUCKETS.items():
        if "play_types" in spec:
            cols = [c for c in spec["play_types"] if c in wide.columns]
            poss = wide[cols].sum(axis=1).reindex(b.index).fillna(0)
            pts = ppp[cols].sum(axis=1).reindex(b.index).fillna(0)
            b[f"{name}|vol"] = poss
            b[f"{name}|ppp"] = (pts / poss.replace(0, np.nan))
        else:
            b[f"{name}|vol"] = b[spec["stat"]].fillna(0)
    b = b.reset_index()
    # strength percentile per season among rotation players: per-40 volume (+ efficiency for scoring buckets)
    rot = b["minutes"] >= MIN_MINUTES
    for name, spec in BUCKETS.items():
        per40 = b[f"{name}|vol"] / b["minutes"].replace(0, np.nan) * 40
        b[f"{name}|p40"] = per40
        vol_pct = per40.where(rot).groupby(b["season_year"]).rank(pct=True) * 100
        if "play_types" in spec:
            eff = b[f"{name}|ppp"].where(rot & (b[f"{name}|vol"] >= 25))
            eff_pct = eff.groupby(b["season_year"]).rank(pct=True) * 100
            b[f"{name}|str"] = (0.6 * vol_pct + 0.4 * eff_pct.fillna(30))
        else:
            b[f"{name}|str"] = vol_pct
    # D1 experience (seasons played up to and including this one)
    b["exp"] = b.groupby("player_id")["season_year"].rank(method="first").astype(int)
    first = b.groupby("player_id")["season_year"].transform("min")
    # seasons before our data starts are invisible: anyone already playing in 2020 may have more experience
    b["exp_unknown"] = first == b["season_year"].min()
    # official rosters (app.eligibility) know the entry year: years in college replaces the box-score count
    from app.eligibility import table as eligibility_table

    el = eligibility_table()
    if not el.empty:
        el = el.dropna(subset=["entry_year"]).drop_duplicates(["person_id", "season_year"])
        m = b[["player_id", "season_year"]].merge(el[["person_id", "season_year", "entry_year"]], how="left",
                                                  left_on=["player_id", "season_year"], right_on=["person_id", "season_year"])
        known = m["entry_year"].notna().values
        b.loc[known, "exp"] = (b.loc[known, "season_year"] - m.loc[known, "entry_year"].values + 1).astype(int)
        b.loc[known, "exp_unknown"] = False
    return b


def player_buckets() -> pd.DataFrame:
    return _player_buckets_all(_stamp())


# ---------------------------------------------------------------------------
# Team detail
# ---------------------------------------------------------------------------

def list_teams(season_year: int) -> list[dict]:
    t = team_summary()
    t = t[t["season_year"] == season_year].sort_values("net_rank")
    cols = ["team_id", "full_name", "conference", "net_ppp", "net_rank", "off_rank", "def_rank", "pace", "three_rate", "tags"]
    return t[cols].to_dict("records")


def team_seasons_available() -> list[int]:
    t = team_summary()
    return sorted(int(x) for x in t["season_year"].unique()) if not t.empty else []


def team_detail(team_id: str, season_year: int) -> dict:
    summ = team_summary()
    row = summ[(summ["team_id"] == team_id) & (summ["season_year"] == season_year)]
    if row.empty:
        raise KeyError("team-season not found")
    r = row.iloc[0]
    style = team_style_frame()
    st = style[(style["team_id"] == team_id) & (style["season_year"] == season_year)]
    d1_avg = style[style["season_year"] == season_year].groupby(["play_type", "defensive"])[["time_pct", "ppp"]].mean()

    def side(defensive: bool) -> list[dict]:
        x = st[st["defensive"] == defensive].sort_values("time_pct", ascending=False)
        out = []
        for p in x.itertuples():
            avg = d1_avg.loc[(p.play_type, defensive)]
            out.append({"play_type": p.play_type, "label": PT_LABEL.get(p.play_type, p.play_type),
                        "share": p.time_pct, "d1_share": round(float(avg["time_pct"]), 2), "ppp": p.ppp,
                        "d1_ppp": round(float(avg["ppp"]), 3), "freq_pct": p.freq_pct, "eff_pct": p.eff_pct,
                        "possessions": p.possessions})
        return out

    pb = player_buckets()
    max_year = int(pb["season_year"].max())
    roster = pb[(pb["team_id"] == team_id) & (pb["season_year"] == season_year)].sort_values("minutes", ascending=False)
    nxt = pb[pb["season_year"] == season_year + 1]
    next_team = nxt.set_index("player_id")["team_name"] if not nxt.empty else pd.Series(dtype=str)
    projected = season_year >= max_year

    portal = views().portal
    portal = portal if portal is not None else pd.DataFrame()
    out_status = {}
    if not portal.empty:
        out_cycle = portal[(portal["cycle_year"] == season_year) & portal["source"].isin(["synergy", "synergy_derived"])]
        out_cycle = out_cycle.dropna(subset=["synergy_player_id"]).sort_values("source").drop_duplicates("synergy_player_id")
        out_status = out_cycle.set_index("synergy_player_id")[["status", "to_team"]].to_dict("index")

    from app.eligibility import for_team

    elig = for_team(team_id, season_year)  # official-roster eligibility engine ({} without roster data)

    def status(p) -> tuple[str, str | None]:
        e = elig.get(p.player_id)
        if not projected:
            if p.player_id in next_team.index:
                return ("Returned", None) if next_team[p.player_id] == p.team_name else ("Transferred", next_team[p.player_id])
            if e and e["status"] == "Transferred":  # on another school's official roster, no box score there
                return ("Transferred", e["next_team"])
            return ("Out of eligibility", None) if e and e["eligibility_left"] == 0 else ("Departed", None)
        # next season's official rosters, when published, are the ground truth
        if e and e["status"] == "Returning":
            return ("Returning", None)
        if e and e["status"] in ("Transferred", "Departed", "Out of eligibility"):
            return (e["status"], e["next_team"])
        s = out_status.get(p.player_id)
        if s:
            return ("In portal" if s["status"] != "Committed" else "Transferred", s.get("to_team"))
        if e and e["eligibility_left"] is not None:
            return ("Out of eligibility", None) if e["eligibility_left"] == 0 else ("Expected back", None)
        if p.exp >= 4 and not p.exp_unknown:
            return ("Likely out of eligibility", None)
        return ("Expected back", None)

    roster_rows = []
    for p in roster.itertuples():
        stt, dest = status(p)
        roster_rows.append({
            "player_id": p.player_id, "name": p.name, "role": p.offensive_role, "minutes": p.minutes,
            "usage": p.usage_proxy, "ppp": p.ppp, "cis_pct": p.cis_pct, "exp": int(p.exp),
            "exp_unknown": bool(p.exp_unknown), "status": stt, "destination": dest,
            **_elig_fields(elig.get(p.player_id)),
        })
    rdf = pd.DataFrame(roster_rows)
    leaving = rdf["status"].isin(["Departed", "Transferred", "In portal", "Out of eligibility", "Likely out of eligibility"]) if not rdf.empty else pd.Series(dtype=bool)

    # ---- needs: share of each skill walking out the door, weighted by how much this team uses it
    needs = []
    if not roster.empty:
        lv = roster["player_id"].isin(rdf.loc[leaving, "player_id"]).values
        for name, spec in BUCKETS.items():
            tot = roster[f"{name}|vol"].sum()
            if tot <= 0:
                continue
            lost = roster.loc[lv, f"{name}|vol"].sum() / tot
            if "play_types" in spec:
                ts_ = st[(~st["defensive"]) & st["play_type"].isin(spec["play_types"])]["time_pct"].sum()
                d1 = sum(d1_avg.loc[(pt_, False), "time_pct"] for pt_ in spec["play_types"] if (pt_, False) in d1_avg.index)
                emphasis = ts_ / d1 if d1 else 1
            else:
                emphasis = 1.0
            needs.append({"skill": name, "lost_share": round(float(lost), 3), "emphasis": round(float(emphasis), 2),
                          # losses drive the ranking; style emphasis nudges it (sqrt, bounded)
                          "need_score": round(float(lost * np.sqrt(min(max(emphasis, 0.5), 2.0))), 3),
                          # biggest individual losses in this skill, with their share of the team total
                          "who": [f"{n} {v / tot:.0%}" for n, v in roster.loc[lv].nlargest(3, f"{name}|vol")[["name", f"{name}|vol"]]
                                  .itertuples(index=False) if v / tot >= 0.05]})
        needs.sort(key=lambda n: -n["need_score"])

    # ---- incoming
    incoming = []
    if not projected:
        prev = pb[pb["season_year"] <= season_year]
        prev_ids = set(prev["player_id"])
        own_before = set(prev.loc[prev["team_id"] == team_id, "player_id"])
        new = pb[(pb["team_id"] == team_id) & (pb["season_year"] == season_year + 1) & ~pb["player_id"].isin(roster["player_id"])]
        prior = pb[pb["season_year"] == season_year].set_index("player_id")
        for p in new.sort_values("minutes", ascending=False).itertuples():
            kind = ("Returning (missed season)" if p.player_id in own_before
                    else "Transfer" if p.player_id in prev_ids else "Freshman / newcomer")
            frm = prior["team_name"].get(p.player_id) if p.player_id in prior.index else None
            if kind == "Transfer" and frm is None:  # sat out a year somewhere else: use her last D1 team
                frm = prev[prev["player_id"] == p.player_id].sort_values("season_year")["team_name"].iloc[-1]
            incoming.append({"player_id": p.player_id, "name": p.name, "kind": kind, "from": frm,
                             "role": p.offensive_role, "minutes_next": p.minutes, "cis_pct_next": p.cis_pct})
    else:
        if not portal.empty:
            ins = portal[(portal["cycle_year"] == season_year) & (portal["to_team"] == r["full_name"]) & (portal["source"] == "synergy")]
            prior = pb[pb["season_year"] == season_year].set_index("player_id")
            for t in ins.itertuples():
                pr = prior.loc[t.synergy_player_id] if t.synergy_player_id in prior.index else None
                incoming.append({"player_id": t.synergy_player_id, "name": t.name, "kind": "Transfer (committed)",
                                 "from": t.from_team, "role": None if pr is None else pr["offensive_role"],
                                 "minutes_prev": None if pr is None else pr["minutes"],
                                 "cis_pct_prev": None if pr is None else pr["cis_pct"]})
        rec = query_df("SELECT name, class_year, rank, committed_school, high_school FROM recruits "
                       "WHERE source = 'espn' AND class_year = ?", [season_year])
        if not rec.empty:
            school = norm_school(r["full_name"])
            hs = rec[(rec["class_year"] == season_year) & rec["committed_school"].map(
                lambda c: isinstance(c, str) and same_school(norm_school(c), school))]
            for h in hs.itertuples():
                incoming.append({"player_id": None, "name": h.name, "kind": "HS recruit",
                                 "from": getattr(h, "high_school", None), "role": None, "espn_rank": h.rank})

    continuity = None
    if not rdf.empty and rdf["minutes"].sum() > 0:
        continuity = round(float(rdf.loc[~leaving, "minutes"].sum() / rdf["minutes"].sum()), 3)

    return {
        "team": {"team_id": team_id, "name": r["full_name"], "conference": r["conference"], "season_year": season_year,
                 "net_ppp": r["net_ppp"], "off_ppp": r["off_ppp"], "def_ppp": r["def_ppp"],
                 "net_rank": r["net_rank"], "off_rank": r["off_rank"], "def_rank": r["def_rank"],
                 "n_teams": int((summ["season_year"] == season_year).sum()),
                 "pace": r["pace"], "pace_pct": r["pace_pct"], "three_rate": r["three_rate"],
                 "three_rate_pct": r["three_rate_pct"], "ft_rate": r["ft_rate"], "ft_rate_pct": r["ft_rate_pct"],
                 "tags": r["tags"]},
        "offense": side(False), "defense": side(True),
        "roster": roster_rows, "continuity": continuity, "projected": projected,
        "needs": needs, "incoming": incoming,
        "history": _history(team_id),
        "seasons": sorted(int(x) for x in summ.loc[summ["team_id"] == team_id, "season_year"].unique()),
    }


def _elig_fields(e: dict | None) -> dict:
    """Official-roster class + eligibility columns for a roster row (None when not on an official roster)."""
    if not e:
        return {"class_official": None, "eligibility_left": None, "eligibility_evidence": []}
    return {"class_official": e.get("academic_year_raw") or e.get("class_code"),
            "eligibility_left": None if e.get("eligibility_left") is None else int(e["eligibility_left"]),
            "eligibility_evidence": e.get("evidence") or []}


def _history(team_id: str) -> list[dict]:
    t = team_summary()
    h = t[t["team_id"] == team_id].sort_values("season_year")
    return h[["season_year", "net_ppp", "net_rank", "off_rank", "def_rank", "pace", "three_rate"]].to_dict("records")


def _same_person(a: str | None, b: str | None) -> bool:
    """Loose name check between a portal listing and the stats row it was linked to (nicknames and suffixes pass)."""
    from rapidfuzz import fuzz

    if not a or not b:
        return True
    return fuzz.token_set_ratio(a.lower(), b.lower()) >= 60


def portal_fits(team_id: str, season_year: int, limit: int = 25, available_only: bool = False) -> list[dict]:
    """Rank the season_year portal class for this team's top needs."""
    det = team_detail(team_id, season_year)
    needs = [n for n in det["needs"] if n["need_score"] > 0.05][:4]
    if not needs:
        return []
    weights = {n["skill"]: n["need_score"] for n in needs}
    wsum = sum(weights.values())
    portal = views().portal
    if portal is None or portal.empty:
        return []
    pool = portal[(portal["cycle_year"] == season_year) & portal["source"].isin(["synergy", "synergy_derived"])]
    # one row per player: Synergy's own status wins over a move inferred from team changes
    pool = (pool.dropna(subset=["synergy_player_id"]).sort_values("source", kind="stable")
                .drop_duplicates("synergy_player_id"))
    pb = player_buckets()
    last = pb[pb["season_year"] == season_year].set_index("player_id")
    team_power = det["team"]["conference"] in POWER
    rows = []
    for t in pool.itertuples():
        if t.synergy_player_id not in last.index:
            continue
        if available_only and t.status == "Committed":
            continue
        p = last.loc[t.synergy_player_id]
        # Team, conference and every stat below come from ONE row: the team she most recently played for. The portal
        # listing's own "from" team can be a school she has already left (Synergy keeps listing a transfer under the
        # old school after she starts playing for the new one), which used to pair an old team name with the new
        # team's conference and numbers.
        team = p["team_name"]
        if team == det["team"]["name"] or team == t.to_team:  # already here, or already playing for her new school
            continue
        if not _same_person(t.name, p["name"]):  # the listing was linked to someone else's stats: show nothing
            continue
        if p["minutes"] < MIN_MINUTES:
            continue
        need_fit = sum(weights[k] * (p.get(f"{k}|str") if pd.notna(p.get(f"{k}|str")) else 0) for k in weights) / wsum
        wn = (views().settings or {}).get("fit_need_weight", 0.65)
        score = wn * need_fit + (1 - wn) * (p["cis_pct"] if pd.notna(p["cis_pct"]) else 0)
        step_up = team_power and (p["conference"] not in POWER)
        rows.append({
            "player_id": t.synergy_player_id, "name": t.name, "from_team": team, "from_conference": p["conference"],
            "status": t.status, "committed_to": t.to_team if t.status == "Committed" else None,
            "role": p["offensive_role"], "minutes": p["minutes"], "usage": p["usage_proxy"], "ppp": p["ppp"],
            "cis_pct": p["cis_pct"], "fit": round(float(need_fit), 1), "score": round(float(score), 1),
            "step_up": bool(step_up),
            "fills": [k for k in weights if pd.notna(p.get(f"{k}|str")) and p.get(f"{k}|str") >= 70],
        })
    rows.sort(key=lambda x: -x["score"])
    return rows[:limit]
