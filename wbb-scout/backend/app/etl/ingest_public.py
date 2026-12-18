"""Ingest public sources: ESPN recruiting classes + ESPN/wehoop season teams -> derived transfers."""

from __future__ import annotations

import time

import pandas as pd

from app.config import get_settings
from app.db import connect, query_df, set_meta, upsert_df
from app.etl.matching import match_recruits
from app.sources import espn, transfers


def ingest_recruits(years: list[int]) -> dict[int, int]:
    out = {}
    with connect() as con:
        for y in years:
            df, reports = espn.fetch_class(y)
            out[y] = upsert_df(con, "recruits", df.drop(columns=["rank_derived"], errors="ignore"))
            con.execute("DELETE FROM scouting_reports WHERE class_year = ?", [y])
            upsert_df(con, "scouting_reports", reports, append=True)
            time.sleep(get_settings().scrape_delay_seconds)
        set_meta(con, "espn_recruits_last_ingest", pd.Timestamp.utcnow().isoformat())
    return out


def ingest_season_teams(years: list[int]) -> dict[str, int]:
    frames = [transfers.load_season_teams(y) for y in years]
    seasons = pd.concat(frames, ignore_index=True)
    moves = transfers.derive_transfers(seasons)
    with connect() as con:
        n = upsert_df(con, "espn_athlete_seasons", seasons[
            ["espn_athlete_id", "season_year", "name", "team_id", "team_name", "games", "minutes", "points"]])
        m = upsert_df(con, "transfers", moves.drop_duplicates(["source", "cycle_year", "name", "from_team"]))
        manual = transfers.load_manual_rankings()
        if not manual.empty:
            upsert_df(con, "transfers", manual)
        set_meta(con, "espn_seasons_last_ingest", pd.Timestamp.utcnow().isoformat())
    return {"athlete_seasons": n, "derived_transfers": m}


def link_to_synergy() -> dict[str, int]:
    """Fuzzy-link ESPN recruits to Synergy player ids (name + committed school + first season)."""
    recruits = query_df("SELECT * FROM recruits WHERE source = 'espn'")
    ps = query_df("SELECT player_id, season_year, name, team_name FROM syn_player_seasons WHERE player_id NOT LIKE 'demo-%'")
    if recruits.empty or ps.empty:
        return {"linked": 0, "review": 0}
    linked = match_recruits(recruits, ps)
    with connect() as con:
        upsert_df(con, "recruits", linked.drop(columns=["needs_review"]))
    return {"linked": int(linked["synergy_player_id"].notna().sum()), "review": int(linked["needs_review"].sum())}
