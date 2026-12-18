"""Transfer detection.

There is no clean public WBB transfer-portal API (On3/247/Verbal Commits are
behind WAFs; Her Hoop Stats disallows scraping). So we combine:

  1. Synergy `/playertransferstatuses` (authoritative where present; pulled in
     etl/ingest_synergy.py).
  2. Derived moves: a player's ESPN team changes between consecutive seasons,
     using sportsdataverse/wehoop's public parquet box scores. Catches every
     transfer who actually played; misses portal entrants who stayed or never
     played.
  3. Manual labels (portal rankings from The IX / Hoops HQ / Just Women's
     Sports) loaded from data/manual/portal_rankings.csv.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.config import ROOT

WEHOOP_BOX = ("https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
              "espn_womens_college_basketball_player_boxscores/player_box_{year}.parquet")
MANUAL = ROOT / "data" / "manual" / "portal_rankings.csv"


def load_season_teams(year: int) -> pd.DataFrame:
    """One row per ESPN athlete for a season: primary team (most minutes), games, minutes, points."""
    box = pd.read_parquet(WEHOOP_BOX.format(year=year))
    for c in ("athlete_id", "team_id"):  # ids are float in some seasons ("4684384.0") and int in others
        box[c] = pd.to_numeric(box[c], errors="coerce").astype("Int64").astype(str)
    box = box[box["athlete_id"] != "<NA>"]
    box["minutes"] = pd.to_numeric(box.get("minutes"), errors="coerce").fillna(0)
    box["points"] = pd.to_numeric(box.get("points"), errors="coerce").fillna(0)
    g = (box.groupby(["athlete_id", "team_id"])
            .agg(name=("athlete_display_name", "first"), team_name=("team_location", "first"),
                 games=("game_id", "nunique"), minutes=("minutes", "sum"), points=("points", "sum"))
            .reset_index().sort_values("minutes", ascending=False)
            .drop_duplicates("athlete_id"))
    g["season_year"] = year
    return g.rename(columns={"athlete_id": "espn_athlete_id"})


def derive_transfers(seasons: pd.DataFrame) -> pd.DataFrame:
    """Rows in espn_athlete_seasons whose team changes year over year -> transfers rows."""
    s = seasons.sort_values(["espn_athlete_id", "season_year"])
    prev = s.groupby("espn_athlete_id").shift(1)
    moved = s[(prev["team_id"].notna()) & (prev["team_id"] != s["team_id"]) & (prev["season_year"] == s["season_year"] - 1)]
    p = prev.loc[moved.index]
    return pd.DataFrame({
        "source": "espn_derived",
        "cycle_year": p["season_year"].astype(int),   # moved after this season
        "name": moved["name"], "position": None, "height_in": None, "eligibility": None,
        "from_team": p["team_name"], "from_conference": None,
        "to_team": moved["team_name"], "to_conference": None,
        "status": "Played", "portal_rank": None, "espn_athlete_id": moved["espn_athlete_id"],
    })


def load_manual_rankings(path: Path = MANUAL) -> pd.DataFrame:
    """CSV columns: cycle_year,name,from_team,to_team,portal_rank,source_url"""
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    df["source"] = "manual"
    return df
