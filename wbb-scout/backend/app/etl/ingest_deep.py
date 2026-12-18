"""Deeper Synergy pulls: full player box, defensive play types, full team adjusted stats,
Synergy player comps and per-game projections. One function per source, all per season."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from rich import print

from app.db import connect, query_df, upsert_df
from app.etl.ingest_synergy import D1_BODY_NAME, PLAY_TYPES, _g
from app.sources.synergy import SynergyClient

D1_GROUP = "648ac7b0a79824aa31db2b3d"


def _snake(k: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower().replace("3_", "3").replace("2_", "2")


def _flat_numeric(d: dict) -> dict:
    return {_snake(k): v for k, v in d.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _seasons(years: list[int] | None) -> pd.DataFrame:
    s = query_df("SELECT season_id, year FROM syn_seasons ORDER BY year")
    return s[s["year"].isin(years)] if years else s


def _d1_body_id() -> str:
    return "54457dcf300969b132fcfb57"


def _write_wide(table: str, df: pd.DataFrame, keys: list[str]) -> int:
    """Create-or-extend a wide table from a dataframe (columns vary by endpoint)."""
    if df.empty:
        return 0
    with connect() as con:
        con.register("_w", df)
        con.execute(f"CREATE TABLE IF NOT EXISTS {table} AS SELECT * FROM _w LIMIT 0")
        have = {r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()}
        for c in df.columns:
            if c not in have:
                con.execute(f'ALTER TABLE {table} ADD COLUMN "{c}" {"DOUBLE" if df[c].dtype.kind in "fi" else "VARCHAR"}')
        cond = " AND ".join(f"{table}.{k} = _w.{k}" for k in keys)
        con.execute(f"DELETE FROM {table} WHERE EXISTS (SELECT 1 FROM _w WHERE {cond})")
        cols = ", ".join(f'"{c}"' for c in df.columns)
        con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM _w")
    return len(df)


def player_box_full(years: list[int] | None = None) -> int:
    syn, n = SynergyClient(), 0
    for sid, year in _seasons(years).itertuples(index=False):
        rows = []
        for b in syn.season_player_boxscores(sid, conferenceId=_d1_body_id()):
            r = _flat_numeric(b)
            r.update(player_id=_g(b, "player", "id"), season_id=sid, season_year=year)
            rows.append(r)
        n += _write_wide("syn_player_box", pd.DataFrame(rows), ["player_id", "season_id"])
        print(f"box {year}: {len(rows)}")
    return n


def team_adjusted_full(years: list[int] | None = None) -> int:
    syn, n = SynergyClient(), 0
    for sid, year in _seasons(years).itertuples(index=False):
        rows = []
        for t in syn.team_adjusted_stats(sid, comparisonGroupId=D1_GROUP):
            r = _flat_numeric(t)
            r.update(team_id=_g(t, "team", "id"), season_id=sid, season_year=year)
            rows.append(r)
        n += _write_wide("syn_team_adjusted", pd.DataFrame(rows), ["team_id", "season_id"])
        print(f"team adjusted {year}: {len(rows)}")
    return n


def defensive_play_types(years: list[int] | None = None) -> int:
    syn = SynergyClient()

    def one(sid: str, year: int) -> int:
        rows = []
        for pt in PLAY_TYPES:
            for r in syn.player_play_type_stats(sid, play_type=pt, defensive=True):
                if _g(r, "team", "conference", "name") != D1_BODY_NAME:
                    continue
                st = r.get("stats") or {}
                rows.append({"player_id": _g(r, "player", "id"), "season_id": sid, "play_type": pt, "defensive": True,
                             "possessions": st.get("possessions"), "ppp": st.get("ppp"),
                             "time_pct": None if st.get("timePercent") is None else round(st["timePercent"] * 100, 2),
                             "ppp_rank": st.get("pppRank")})
        df = pd.DataFrame(rows).drop_duplicates(["player_id", "season_id", "play_type", "defensive"])
        with connect() as con:
            upsert_df(con, "syn_play_types", df)
        print(f"defensive play types {year}: {len(df)}")
        return len(df)

    with ThreadPoolExecutor(max_workers=7) as pool:
        return sum(pool.map(lambda r: one(*r), list(_seasons(years).itertuples(index=False))))


def comps_and_projections(years: list[int] | None = None, workers: int = 12) -> dict:
    syn = SynergyClient()
    syn._access_token()
    out = {"comps": 0, "projections": 0}
    for sid, year in _seasons(years).itertuples(index=False):
        teams = query_df("SELECT DISTINCT team_id FROM syn_team_seasons WHERE season_id = ?", [sid])["team_id"].tolist()

        def team(tid: str):
            comps, proj = [], []
            for c in syn.paginate("/api/playercomps", seasonId=sid, teamId=tid):
                for x in c.get("comps") or []:
                    comps.append({"player_id": _g(c, "player", "id"), "season_id": sid, "category": c.get("category"),
                                  "comp_player_id": _g(x, "player", "id"), "comp_name": _g(x, "player", "name"),
                                  "comp_season": _g(x, "season", "name"), "comp_league": _g(x, "league", "name"),
                                  "score": x.get("score"), "rank": x.get("rank")})
            for p in syn.paginate("/api/playerprojections", seasonId=sid, teamId=tid):
                r = _flat_numeric(p)
                r.update(player_id=_g(p, "player", "id"), team_id=tid, season_id=sid, season_year=year)
                proj.append(r)
            return comps, proj

        comps, proj = [], []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for c, p in pool.map(team, teams):
                comps += c
                proj += p
        cdf = pd.DataFrame(comps)
        with connect() as con:
            con.execute("DELETE FROM syn_comps WHERE season_id = ?", [sid])
            if not cdf.empty:
                upsert_df(con, "syn_comps", cdf, append=True)
        out["comps"] += len(cdf)
        out["projections"] += _write_wide("syn_projections", pd.DataFrame(proj), ["player_id", "season_id"])
        print(f"comps/projections {year}: {len(cdf)} comps, {len(proj)} projections")
    return out


def run_all(years: list[int] | None = None) -> dict:
    return {
        "box": player_box_full(years), "team_adjusted": team_adjusted_full(years),
        "defense": defensive_play_types(years), **comps_and_projections(years),
    }
