"""Builds the analytical views the API serves. Recomputed when the DB file changes."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.config import get_settings
from app.db import query_df
from app.features.geography import division, exposure_hub, region
from app.features.success import (
    active_settings,
    expected_outcome,
    recruit_outcomes,
    season_cis,
    transfer_translation,
)

POWER = {"SEC", "Big Ten", "ACC", "Big 12", "Big East", "Pacific-12"}  # Pac-12 counts for pre-2025 seasons


@dataclass
class Views:
    seasons: pd.DataFrame
    recruits: pd.DataFrame
    transfers: pd.DataFrame
    play_types: pd.DataFrame
    source: str  # 'demo' | 'live' | 'empty'
    portal: pd.DataFrame | None = None  # raw transfer rows, ids mapped to person ids
    # inputs kept so the Calibration page can recompute with different settings
    raw_ps: pd.DataFrame | None = None
    raw_ts: pd.DataFrame | None = None
    rec_base: pd.DataFrame | None = None
    aau: pd.DataFrame | None = None
    wnba: set | None = None
    settings: dict | None = None
    talent: dict | None = None  # fitted Team-Neutral Talent parameters (features/talent.py)


_cache: dict[str, tuple[float, Views]] = {}


REFRESH_SECONDS = 600
_version = {"value": 0.0, "checked": 0.0}


def data_version(force: bool = False) -> float:
    """DB mtime, re-read at most every REFRESH_SECONDS.

    Ingests write constantly; without this every request would rebuild every cache.
    POST /api/refresh forces a re-read.
    """
    import time

    now = time.time()
    if force or now - _version["checked"] > REFRESH_SECONDS or not _version["value"]:
        path = get_settings().db_path
        _version["value"] = path.stat().st_mtime if path.exists() else 0
        _version["checked"] = now
    return _version["value"]


def views() -> Views:
    ver = data_version()
    if "v" in _cache and _cache["v"][0] == ver:
        return _cache["v"][1]
    v = _build()
    _cache["v"] = (ver, v)
    return v


def _build() -> Views:
    ps = query_df("SELECT * FROM syn_player_seasons")
    ts = query_df("SELECT * FROM syn_team_seasons")
    rec = query_df("SELECT * FROM recruits WHERE synergy_player_id IS NOT NULL OR source = 'espn'")
    # manual corrections from the Data Quality page (re-links / unlinks happen before the person mapping)
    from app.quality import apply_overrides
    rec = apply_overrides(rec, "recruit")
    tr = query_df("SELECT * FROM transfers")
    pt = query_df("SELECT * FROM syn_play_types")

    live = (~ps["player_id"].astype(str).str.startswith("demo-")).any() if not ps.empty else False
    if live:  # prefer real data once it exists
        ps = ps[~ps["player_id"].str.startswith("demo-")]
        rec, tr = rec[rec["source"] != "demo"], tr[tr["source"] != "demo"]
    else:  # demo mode: don't mix half-ingested real recruits into fake outcomes
        rec, tr = rec[rec["source"] == "demo"], tr[tr["source"] == "demo"]
    source = "live" if live else ("demo" if not ps.empty else "empty")
    if ps.empty:
        return Views(ps, rec, tr, pt, source)

    aau = wnba = None
    if live:
        # Synergy issues a new id per school: collapse everything onto the career (person) id
        pmap = query_df("SELECT player_id, career_id FROM syn_player_map").set_index("player_id")["career_id"]
        person = lambda s: s.map(pmap).fillna(s)
        ps["synergy_id"] = ps["player_id"]
        ps["name"] = ps["name"].str.replace(r"\s+", " ", regex=True).str.strip()
        ps["player_id"] = person(ps["player_id"])
        ps = ps.sort_values("minutes", ascending=False).drop_duplicates(["player_id", "season_id"])
        ps = apply_overrides(ps, "person")
        pt["player_id"] = person(pt["player_id"])
        pt = pt.drop_duplicates(["player_id", "season_id", "play_type", "defensive"])
        rec["synergy_player_id"] = rec["synergy_player_id"].where(rec["synergy_player_id"].isna(), person(rec["synergy_player_id"]))
        tr["synergy_player_id"] = tr["synergy_player_id"].where(tr["synergy_player_id"].isna(), person(tr["synergy_player_id"]))
        aau, wnba = _grassroots_and_pro()

    st = active_settings()
    seasons = season_cis(ps, ts, st)
    if live:
        tr = pd.concat([tr, _derived_transfers(seasons, tr)], ignore_index=True)

    rec_base = rec.copy()
    rec = recruit_view(rec_base, seasons, st, aau, wnba)

    # ---- transfers: pre vs post ------------------------------------------
    trans = transfer_translation(seasons, tr) if not tr.empty else pd.DataFrame()
    if not trans.empty:
        trans["from_power"] = trans["from_conference"].isin(POWER)
        trans["to_power"] = trans["to_conference"].isin(POWER)
        trans["move"] = np.select(
            [~trans["from_power"] & trans["to_power"], trans["from_power"] & ~trans["to_power"]],
            ["Step up", "Step down"], "Lateral")
        trans["outcome"] = np.select(
            [trans["post_cis_pct"].isna(), trans["delta_cis_pct"] >= 5, trans["delta_cis_pct"] <= -10],
            ["Pending", "Translated", "Struggled"], "Held steady")

    return Views(seasons, rec, trans, pt, source, portal=tr, raw_ps=ps, raw_ts=ts, rec_base=rec_base,
                 aau=aau, wnba=wnba, settings=st, talent=seasons.attrs.get("talent"))


def recruit_view(rec: pd.DataFrame, seasons: pd.DataFrame, st: dict, aau=None, wnba=None) -> pd.DataFrame:
    """Recruits + college outcome, expected-for-rank, value over rank, archetype, geography."""
    if rec is None or rec.empty:
        return rec
    rec = rec.sort_values("rank").drop_duplicates(["class_year", "name"])
    cy = rec.dropna(subset=["synergy_player_id"]).set_index("synergy_player_id")["class_year"]
    cy = cy[~cy.index.duplicated()]
    out = recruit_outcomes(seasons, cy, st)
    # only classes that have played at least one college season
    rec = rec[rec["class_year"] < seasons["season_year"].max()]
    rec = rec.merge(out, left_on="synergy_player_id", right_index=True, how="left")
    linked = rec["synergy_player_id"].notna()
    # linked but no qualifying seasons = a real miss (0); unlinked = unknown, kept out of the stats
    rec.loc[linked, "outcome_pct"] = rec.loc[linked, "outcome_pct"].fillna(0)
    rec.loc[linked, "tier"] = rec.loc[linked, "tier"].fillna("No D1 record")
    rec.loc[~linked, "tier"] = "Unlinked"
    if aau is not None:
        rec = rec.drop(columns=["aau_program", "aau_circuit"], errors="ignore").merge(
            aau, left_on="synergy_player_id", right_index=True, how="left")
        rec.loc[linked.values & rec["aau_circuit"].isna().values, "aau_circuit"] = "No shoe circuit"
        rec["reached_wnba"] = rec["synergy_player_id"].isin(wnba)
    from app.quality import apply_overrides
    rec = apply_overrides(rec, "person", id_col="synergy_player_id")
    # expectation per class from ESPN rank and/or grade (Calibration: basis_grade_weight)
    for c in ("expected_rank", "expected_grade", "expected_pct"):
        rec[c] = np.nan
    grade = rec["grade"] if "grade" in rec else pd.Series(np.nan, index=rec.index)
    for _, g in rec.groupby("class_year"):
        e = expected_outcome(g["rank"], grade.loc[g.index], g["outcome_pct"], st.get("basis_grade_weight", 1.0))
        rec.loc[g.index, e.columns] = e.values
    # value_over_rank keeps its name across the app; it is outcome minus the *configured* expectation
    rec["value_over_rank"] = rec["outcome_pct"] - rec["expected_pct"]
    rec["value_over_grade"] = rec["outcome_pct"] - rec["expected_grade"]
    rec["value_over_rank_only"] = rec["outcome_pct"] - rec["expected_rank"]
    role = (seasons.sort_values("minutes", ascending=False).drop_duplicates("player_id")
                   .set_index("player_id")["offensive_role"])
    rec["college_role"] = rec["synergy_player_id"].map(role)
    rec["region"] = rec["state"].map(region)
    rec["division"] = rec["state"].map(division)
    rec["exposure_hub"] = rec["hometown"].map(exposure_hub)
    rec["hub_flag"] = np.where(rec["exposure_hub"].notna(), "Exposure hub", "Outside hubs")
    rec["final_team"] = rec["synergy_player_id"].map(
        seasons.sort_values("season_year").drop_duplicates("player_id", keep="last").set_index("player_id")["team_name"])
    return rec


CIRCUITS = {"NGL": "Nike EYBL", "AdG": "Adidas 3SSB", "UAG": "Under Armour UAA"}


def _grassroots_and_pro() -> tuple[pd.DataFrame, set]:
    """Per career: most recent shoe-circuit team (AAU) and whether she reached the WNBA."""
    ci = query_df("SELECT career_id, league_abbr, team_name, season_year FROM syn_career_items")
    g = ci[ci["league_abbr"].isin(CIRCUITS)].sort_values("season_year").drop_duplicates("career_id", keep="last")
    aau = pd.DataFrame({"aau_program": g["team_name"].str.replace(r"\s*\d{2}U$", "", regex=True).values,
                        "aau_circuit": g["league_abbr"].map(CIRCUITS).values}, index=g["career_id"].values)
    wnba = set(ci.loc[ci["league_abbr"] == "W", "career_id"])
    return aau, wnba


def _derived_transfers(seasons: pd.DataFrame, tr: pd.DataFrame) -> pd.DataFrame:
    """Team changes between consecutive Synergy seasons, for moves Synergy has no transfer status for
    (its statuses only start with the 2023 cycle)."""
    s = seasons.sort_values(["player_id", "season_year"])[["player_id", "season_year", "name", "team_name", "conference"]]
    nxt = s.groupby("player_id").shift(-1)
    moved = s[nxt["team_name"].notna() & (nxt["team_name"] != s["team_name"]) & (nxt["season_year"] == s["season_year"] + 1)]
    d = pd.DataFrame({
        "source": "synergy_derived", "cycle_year": moved["season_year"].values, "name": moved["name"].values,
        "from_team": moved["team_name"].values, "from_conference": moved["conference"].values,
        "to_team": nxt.loc[moved.index, "team_name"].values, "to_conference": nxt.loc[moved.index, "conference"].values,
        "synergy_player_id": moved["player_id"].values, "height_in": None,
    })
    if not tr.empty and "synergy_player_id" in tr:
        have = set(zip(tr["synergy_player_id"].dropna(), tr.loc[tr["synergy_player_id"].notna(), "cycle_year"]))
        d = d[[(p, c) not in have for p, c in zip(d["synergy_player_id"], d["cycle_year"])]]
    return d


def breakdown(df: pd.DataFrame, by: str, metric: str = "value_over_rank") -> list[dict]:
    if df.empty or by not in df:
        return []
    g = (df.dropna(subset=[by]).groupby(by)[metric]
           .agg(["mean", "count", "std"]).reset_index().rename(columns={by: "group"}))
    g["se"] = g["std"] / np.sqrt(g["count"])
    g = g[g["count"] >= 5].sort_values("mean", ascending=False)
    return g.drop(columns="std").round(2).to_dict("records")
