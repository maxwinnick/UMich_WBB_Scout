"""Recruiting pipelines: where players come from, where they go, and how they turn out.

Origins: ESPN recruit hometown (when the player was an ESPN-ranked recruit), else ESPN
athlete birthplace. ESPN athletes are matched to Synergy people by (season, normalized
name, school). Synergy teams get a campus location from the ESPN team that shares the
most of their players.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import POWER, data_version, views
from app.db import query_df
from app.etl.matching import norm_name, norm_school, same_school
from app.features.geography import METRO_COORDS, STATE_NAMES, _miles, place

LEVELS = {"region": "region", "division": "division", "state": "state", "metro": "metro", "country": "country"}


@lru_cache(maxsize=2)
def _match(_v: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(person -> espn_athlete_id, synergy team_id -> espn_team_id)."""
    v = views()
    s = v.seasons[["player_id", "season_year", "name", "team_id", "team_name"]].copy()
    e = query_df("SELECT espn_athlete_id, season_year, name, team_id AS espn_team_id, team_name AS espn_team FROM espn_athlete_seasons")
    s["n"] = s["name"].map(norm_name)
    e["n"] = e["name"].map(norm_name)
    m = s.merge(e, on=["season_year", "n"], suffixes=("", "_e"))
    # disambiguate same-name pairs by school
    m["school_ok"] = [same_school(norm_school(a), norm_school(b)) or same_school(norm_school(b), norm_school(a))
                      for a, b in zip(m["espn_team"], m["team_name"])]
    m["dups"] = m.groupby(["player_id", "season_year"])["espn_athlete_id"].transform("nunique")
    m = m[(m["dups"] == 1) | m["school_ok"]]
    person = (m.groupby(["player_id", "espn_athlete_id"]).size().reset_index(name="k")
                .sort_values("k", ascending=False).drop_duplicates("player_id")[["player_id", "espn_athlete_id"]])
    team = (m.groupby(["team_id", "espn_team_id"]).size().reset_index(name="k")
              .sort_values("k", ascending=False).drop_duplicates("team_id")[["team_id", "espn_team_id"]])
    return person, team


@lru_cache(maxsize=2)
def _team_geo(_v: float) -> pd.DataFrame:
    _, team = _match(_v)
    et = query_df("SELECT * FROM espn_teams")
    t = team.merge(et, on="espn_team_id", how="left")
    syn = query_df("SELECT team_id, full_name, conference FROM syn_teams WHERE league_id <> 'demo'")
    t = syn.merge(t, on="team_id", how="left")
    geo = [place(c, s) if isinstance(s, str) else {} for c, s in zip(t["city"], t["state"])]
    t["campus_lat"] = [g.get("lat") for g in geo]
    t["campus_lon"] = [g.get("lon") for g in geo]
    t["campus_metro"] = [g.get("metro") for g in geo]
    return t


def team_geo() -> pd.DataFrame:
    return _team_geo(data_version())


@lru_cache(maxsize=2)
def _origins(_v: float) -> pd.DataFrame:
    """One row per person: origin + career summary."""
    v = views()
    s = v.seasons
    person, _ = _match(_v)
    ea = query_df("SELECT * FROM espn_athletes")
    o = person.merge(ea, on="espn_athlete_id", how="left")

    # career summary per person
    s2 = s.sort_values("season_year")
    car = s2.groupby("player_id").agg(
        name=("name", "last"), seasons=("season_year", "nunique"), first_year=("season_year", "min"),
        last_year=("season_year", "max"), first_team=("team_name", "first"), last_team=("team_name", "last"),
        first_team_id=("team_id", "first"), last_team_id=("team_id", "last"),
        peak_pct=("cis_pct", "max"), minutes=("minutes", "sum"), role=("offensive_role", lambda x: x.mode().iloc[0] if x.notna().any() else None),
    ).reset_index()
    teams_by_person = s2.groupby("player_id")["team_id"].apply(lambda x: list(dict.fromkeys(x))).rename("team_ids")
    car = car.merge(teams_by_person, left_on="player_id", right_index=True)
    car["star"] = car["peak_pct"] >= 90
    car["starter"] = car["peak_pct"] >= 70
    car["rotation"] = car["minutes"] >= 300

    df = car.merge(o.drop(columns=["name"]), on="player_id", how="left")

    # ESPN recruits: hometown + rank override birthplace
    r = v.recruits
    if r is not None and not r.empty:
        rr = r.dropna(subset=["synergy_player_id"]).drop_duplicates("synergy_player_id")[
            ["synergy_player_id", "class_year", "rank", "hometown", "state", "high_school", "aau_program", "aau_circuit",
             "value_over_rank", "outcome_pct", "tier", "reached_wnba", "height_in"]].rename(
            columns={"synergy_player_id": "player_id", "state": "r_state", "height_in": "r_height"})
        df = df.merge(rr, on="player_id", how="left")
        has_r = df["hometown"].notna()
        df.loc[has_r, "city"] = df.loc[has_r, "hometown"].str.rsplit(",", n=1).str[0]
        df.loc[has_r, "state"] = df.loc[has_r, "r_state"]
        df.loc[has_r & df["country"].isna(), "country"] = "USA"
        df["height_in"] = df["height_in"].fillna(df["r_height"])
    else:
        for c in ["class_year", "rank", "high_school", "aau_program", "aau_circuit", "value_over_rank", "tier", "reached_wnba"]:
            df[c] = np.nan

    # AAU for everyone (career items), not just ranked recruits
    from app.analytics import _grassroots_and_pro
    aau, wnba = _grassroots_and_pro()
    df = df.merge(aau.rename(columns={"aau_program": "aau_program2", "aau_circuit": "aau_circuit2"}),
                  left_on="player_id", right_index=True, how="left")
    df["aau_program"] = df["aau_program"].fillna(df["aau_program2"])
    df["aau_circuit"] = df["aau_circuit"].fillna(df["aau_circuit2"])
    df["wnba"] = df["player_id"].isin(wnba)
    df = df.drop(columns=["aau_program2", "aau_circuit2", "r_state", "r_height"], errors="ignore")

    from app.quality import apply_overrides
    df = apply_overrides(df, "person")
    geo = [place(c if isinstance(c, str) else None, st if isinstance(st, str) else None,
                 k if isinstance(k, str) else ("USA" if isinstance(st, str) else None))
           if (isinstance(st, str) or isinstance(k, str)) else {} for c, st, k in zip(df["city"], df["state"], df["country"])]
    for key in ["state", "region", "division", "metro", "hub", "lat", "lon", "intl"]:
        df[key if key != "state" else "home_state"] = [g.get(key) for g in geo]
    df["country"] = [g.get("country") for g in geo]
    df["known_origin"] = df["home_state"].notna() | df["intl"].fillna(False).astype(bool)

    # distance from home to first college
    tg = team_geo().set_index("team_id")
    camp = df["first_team_id"].map(tg["campus_lat"]), df["first_team_id"].map(tg["campus_lon"])
    df["campus_state"] = df["first_team_id"].map(tg["state"])
    df["miles_from_home"] = [
        _miles((a, b), (c, d)) if all(pd.notna(x) for x in (a, b, c, d)) else np.nan
        for a, b, c, d in zip(df["lat"], df["lon"], camp[0], camp[1])]
    df["in_state"] = (df["home_state"] == df["campus_state"]) & df["home_state"].notna()
    return df


def origins() -> pd.DataFrame:
    return _origins(data_version())


# ---------------------------------------------------------------------------
# Geography view
# ---------------------------------------------------------------------------

def geo_summary(level: str = "state", since: int | None = None) -> list[dict]:
    col = {"state": "home_state"}.get(level, LEVELS.get(level, "home_state"))
    o = origins()
    o = o[o["known_origin"]]
    if level in ("metro", "state", "division", "region"):
        o = o[~o["intl"].fillna(False).astype(bool)] if level != "division" else o
    if since:
        o = o[o["first_year"] >= since]
    g = o.groupby(col)
    out = pd.DataFrame({
        "players": g.size(), "rotation": g["rotation"].sum(), "starters": g["starter"].sum(), "stars": g["star"].sum(),
        "wnba": g["wnba"].sum(), "espn_ranked": g["rank"].apply(lambda x: x.notna().sum()),
        "top100": g["rank"].apply(lambda x: (x <= 100).sum()), "value_over_rank": g["value_over_rank"].mean(),
        "in_state": g["in_state"].mean(), "miles": g["miles_from_home"].median(),
        "lat": g["lat"].mean(), "lon": g["lon"].mean(),
    }).reset_index().rename(columns={col: "area"})
    out = out[out["area"].notna()]
    # stars the rankings missed: became stars without being ESPN top-100
    missed = o[o["star"] & ~(o["rank"] <= 100)].groupby(col).size()
    out["unranked_stars"] = out["area"].map(missed).fillna(0).astype(int)
    out["star_rate"] = out["stars"] / out["rotation"].replace(0, np.nan)
    if level == "metro":
        out["lat"] = out["area"].map(lambda a: METRO_COORDS.get(a, (None, None))[0]).fillna(out["lat"])
        out["lon"] = out["area"].map(lambda a: METRO_COORDS.get(a, (None, None))[1]).fillna(out["lon"])
    if level == "state":
        out["label"] = out["area"].map(STATE_NAMES)
    return out.sort_values("players", ascending=False).round(3).to_dict("records")


def area_detail(level: str, area: str) -> dict:
    col = {"state": "home_state"}.get(level, LEVELS.get(level, "home_state"))
    o = origins()
    a = o[o[col] == area]
    if a.empty:
        return {"area": area, "players": []}
    dest = (a.explode("team_ids").groupby("team_ids").agg(players=("player_id", "nunique"), stars=("star", "sum"))
              .reset_index().rename(columns={"team_ids": "team_id"}))
    tg = team_geo().set_index("team_id")
    dest["team"] = dest["team_id"].map(tg["full_name"])
    dest["conference"] = dest["team_id"].map(tg["conference"])
    hs = a.dropna(subset=["high_school"]).groupby("high_school").agg(
        players=("player_id", "size"), stars=("star", "sum"), best_rank=("rank", "min")).reset_index()
    aau = a.dropna(subset=["aau_program"]).groupby(["aau_program", "aau_circuit"]).agg(
        players=("player_id", "size"), stars=("star", "sum")).reset_index()
    metros = a.groupby("metro").agg(players=("player_id", "size"), stars=("star", "sum")).reset_index()
    cols = ["player_id", "name", "city", "home_state", "metro", "first_team", "last_team", "first_year", "seasons",
            "peak_pct", "star", "wnba", "rank", "class_year", "value_over_rank", "aau_program", "aau_circuit", "role", "height_in"]
    return {
        "area": area, "label": STATE_NAMES.get(area, area) if level == "state" else area, "level": level, "n": len(a),
        "players": a.sort_values("peak_pct", ascending=False)[cols].head(60).to_dict("records"),
        "destinations": dest.sort_values(["players", "stars"], ascending=False).head(15).to_dict("records"),
        "high_schools": hs.sort_values(["players", "stars"], ascending=False).head(12).to_dict("records"),
        "aau": aau.sort_values(["players", "stars"], ascending=False).head(12).to_dict("records"),
        "metros": metros.sort_values("players", ascending=False).head(12).to_dict("records"),
        "in_state": float(a["in_state"].mean()) if len(a) else None,
        "median_miles": float(a["miles_from_home"].median()) if a["miles_from_home"].notna().any() else None,
    }


# ---------------------------------------------------------------------------
# Team pipeline
# ---------------------------------------------------------------------------

def team_pipeline(team_id: str) -> dict:
    o = origins()
    on_team = o[o["team_ids"].map(lambda t: team_id in t)]
    tg = team_geo().set_index("team_id")
    me = tg.loc[team_id] if team_id in tg.index else None
    v = views()

    known = on_team[on_team["known_origin"]]
    by_state = known.groupby("home_state").agg(players=("player_id", "size"), stars=("star", "sum")).reset_index()
    by_metro = known.groupby("metro").agg(players=("player_id", "size"), stars=("star", "sum"),
                                          lat=("lat", "mean"), lon=("lon", "mean")).reset_index()
    by_metro["lat"] = by_metro["metro"].map(lambda a: METRO_COORDS.get(a, (None, None))[0]).fillna(by_metro["lat"])
    by_metro["lon"] = by_metro["metro"].map(lambda a: METRO_COORDS.get(a, (None, None))[1]).fillna(by_metro["lon"])
    by_country = known[known["intl"].fillna(False).astype(bool)].groupby("country").size().rename("players").reset_index()
    circuits = on_team.groupby(on_team["aau_circuit"].fillna("No shoe circuit")).size().rename("players").reset_index()

    # HS recruiting by class: ESPN-ranked signees (first college = this team)
    signed = on_team[(on_team["first_team_id"] == team_id) & on_team["rank"].notna()]
    classes = signed.groupby("class_year").agg(
        signees=("player_id", "size"), avg_rank=("rank", "mean"), best_rank=("rank", "min"),
        avg_value=("value_over_rank", "mean")).reset_index()

    # development: do this program's recruits beat their ranking? (vs D1 average 0)
    dev = signed["value_over_rank"].dropna()
    all_dev = v.recruits.dropna(subset=["value_over_rank"]) if v.recruits is not None else pd.DataFrame()
    dev_rank = None
    if not all_dev.empty and len(dev) >= 3:
        firsts = o.dropna(subset=["value_over_rank"]).groupby("first_team_id")["value_over_rank"].agg(["mean", "count"])
        firsts = firsts[firsts["count"] >= 3]
        dev_rank = int((firsts["mean"] > dev.mean()).sum() + 1)
        dev_n = len(firsts)
    else:
        dev_n = None

    # transfer pipelines (Synergy-person level)
    s = v.seasons.sort_values("season_year")
    nxt = s.groupby("player_id").shift(-1)
    moves = pd.DataFrame({"player_id": s["player_id"], "from": s["team_id"], "to": nxt["team_id"], "year": s["season_year"]})
    moves = moves[moves["to"].notna() & (moves["from"] != moves["to"])]
    tin = moves[moves["to"] == team_id].groupby("from").size().rename("players").reset_index().rename(columns={"from": "team_id"})
    tout = moves[moves["from"] == team_id].groupby("to").size().rename("players").reset_index().rename(columns={"to": "team_id"})
    for t in (tin, tout):
        t["team"] = t["team_id"].map(tg["full_name"])
        t["conference"] = t["team_id"].map(tg["conference"])

    cols = ["player_id", "name", "city", "home_state", "metro", "country", "first_year", "last_year", "peak_pct", "star",
            "rank", "class_year", "value_over_rank", "aau_program", "aau_circuit", "miles_from_home", "role", "height_in"]
    return {
        "team": None if me is None else {"name": me["full_name"], "city": me["city"], "state": me["state"],
                                         "lat": me["campus_lat"], "lon": me["campus_lon"], "logo": me["logo"],
                                         "color": me["color"]},
        "n_players": len(on_team), "known": len(known),
        "in_state": float(known["in_state"].mean()) if len(known) else None,
        "median_miles": float(known["miles_from_home"].median()) if known["miles_from_home"].notna().any() else None,
        "intl_share": float(known["intl"].fillna(False).astype(bool).mean()) if len(known) else None,
        "by_state": by_state.sort_values("players", ascending=False).to_dict("records"),
        "by_metro": by_metro.sort_values("players", ascending=False).head(25).to_dict("records"),
        "by_country": by_country.sort_values("players", ascending=False).to_dict("records"),
        "circuits": circuits.sort_values("players", ascending=False).to_dict("records"),
        "classes": classes.sort_values("class_year").to_dict("records"),
        "development": None if dev.empty else {"mean_value_over_rank": float(dev.mean()), "n": len(dev),
                                               "rank": dev_rank, "of": dev_n},
        "transfers_in": tin.sort_values("players", ascending=False).head(10).to_dict("records"),
        "transfers_out": tout.sort_values("players", ascending=False).head(10).to_dict("records"),
        "players": on_team.sort_values(["last_year", "peak_pct"], ascending=False)[cols].head(80).to_dict("records"),
    }


# ---------------------------------------------------------------------------
# AAU programs
# ---------------------------------------------------------------------------

def aau_programs(circuit: str | None = None) -> list[dict]:
    o = origins().dropna(subset=["aau_program"])
    if circuit:
        o = o[o["aau_circuit"] == circuit]
    g = o.groupby(["aau_program", "aau_circuit"])
    out = pd.DataFrame({
        "players": g.size(), "stars": g["star"].sum(), "starters": g["starter"].sum(), "wnba": g["wnba"].sum(),
        "top100": g["rank"].apply(lambda x: (x <= 100).sum()), "value_over_rank": g["value_over_rank"].mean(),
        "home_metro": g["metro"].agg(lambda x: x.mode().iloc[0] if x.notna().any() else None),
        "power_share": g["last_team_id"].apply(lambda x: x.map(team_geo().set_index("team_id")["conference"]).isin(POWER).mean()),
    }).reset_index()
    out = out[out["players"] >= 3]
    return out.sort_values(["stars", "players"], ascending=False).round(3).to_dict("records")
