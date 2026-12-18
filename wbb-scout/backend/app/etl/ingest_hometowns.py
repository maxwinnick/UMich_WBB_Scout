"""Hometowns + measurables for every D1 player (ESPN core athlete records), and city coordinates
(US Census Gazetteer places, public domain) so origins can be placed on a map and rolled up to metros."""

from __future__ import annotations

import io
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd
from rich import print

from app.config import ROOT, get_settings
from app.db import connect, query_df, upsert_df

CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/womens-college-basketball/athletes/{}"
GAZETTEER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_place_national.zip"
GAZ_FILE = ROOT / "data" / "reference" / "gazetteer_places.parquet"


def ingest_athletes(min_games: int = 5, workers: int = 6, refresh: bool = False) -> int:
    ids = query_df("SELECT DISTINCT espn_athlete_id FROM espn_athlete_seasons WHERE games >= ?", [min_games])["espn_athlete_id"]
    if not refresh:
        have = set(query_df("SELECT espn_athlete_id FROM espn_athletes")["espn_athlete_id"])
        ids = [i for i in ids if i not in have]
    print(f"athletes to fetch: {len(ids)}")
    client = httpx.Client(timeout=20, headers={"User-Agent": get_settings().scrape_user_agent})

    def one(aid: str) -> dict | None:
        try:
            d = client.get(CORE.format(aid)).json()
        except Exception:  # noqa: BLE001
            return None
        bp = d.get("birthPlace") or {}
        return {"espn_athlete_id": aid, "name": d.get("fullName"), "city": bp.get("city"), "state": bp.get("state"),
                "country": bp.get("country"), "height_in": d.get("height") or None, "weight": d.get("weight") or None,
                "position": (d.get("position") or {}).get("abbreviation")}

    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, r in enumerate(pool.map(one, ids), 1):
            if r:
                rows.append(r)
            if i % 2000 == 0:
                print(f"  {i}/{len(ids)}")
    with connect() as con:
        n = upsert_df(con, "espn_athletes", pd.DataFrame(rows))
    print(f"saved {n}")
    return n


def load_gazetteer() -> pd.DataFrame:
    """City -> lat/lon for every US Census place (cached locally as parquet)."""
    if GAZ_FILE.exists():
        return pd.read_parquet(GAZ_FILE)
    r = httpx.get(GAZETTEER, timeout=60, follow_redirects=True)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        df = pd.read_csv(z.open(name), sep="\t", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    df["city"] = (df["NAME"].str.replace(r"\s+(city|town|village|CDP|borough|municipality|city and borough|"
                                          r"urban county|consolidated government.*|metropolitan government.*|"
                                          r"unified government.*|\(balance\))$", "", regex=True).str.strip())
    out = pd.DataFrame({"state": df["USPS"], "city": df["city"], "lat": df["INTPTLAT"].astype(float),
                        "lon": df["INTPTLONG"].astype(float), "pop_land_sqmi": df["ALAND_SQMI"].astype(float)})
    out = out.sort_values("pop_land_sqmi", ascending=False).drop_duplicates(["state", "city"])
    GAZ_FILE.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(GAZ_FILE)
    return out


TEAM = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/womens-college-basketball/teams/{}"


def ingest_teams(workers: int = 6) -> int:
    """ESPN team records: campus city/state (venue), colors, logo."""
    ids = query_df("SELECT DISTINCT team_id FROM espn_athlete_seasons GROUP BY team_id HAVING count(*) >= 20")["team_id"].tolist()
    client = httpx.Client(timeout=20, headers={"User-Agent": get_settings().scrape_user_agent})

    def one(tid: str) -> dict | None:
        try:
            d = client.get(TEAM.format(tid)).json()
        except Exception:  # noqa: BLE001
            return None
        addr = ((d.get("venue") or {}).get("address") or {})
        logo = next((lg.get("href") for lg in d.get("logos") or []), None)
        return {"espn_team_id": tid, "location": d.get("location"), "display_name": d.get("displayName"),
                "abbreviation": d.get("abbreviation"), "color": d.get("color"), "alt_color": d.get("alternateColor"),
                "logo": logo, "city": addr.get("city"), "state": addr.get("state")}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [r for r in pool.map(one, ids) if r]
    with connect() as con:
        n = upsert_df(con, "espn_teams", pd.DataFrame(rows))
    print(f"teams saved {n}")
    return n
