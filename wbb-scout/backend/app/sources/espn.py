"""ESPN women's college basketball recruiting rankings via ESPN's (undocumented) core API.

Verified 2026-10-18, no key required:
  class list  sports.core.api.espn.com/v2/sports/basketball/leagues/womens-college-basketball/recruiting/{YEAR}/athletes?limit=500
  team        .../womens-college-basketball/seasons/{YEAR}/teams/{id}

Per recruit we get grade, rank attributes (rank/positionRank/stateRank/regionRank),
height, position, hometown, high school, commitment, ESPN scouting blurbs, and
`athlete.alternateId` == the player's ESPN *college* athlete id (exact join key).

Gotchas:
  * `alternateId` (college id) is only populated for classes <= 2022; later
    classes are linked by fuzzy name + school matching.
  * Explicit `rank` exists only for classes <= 2022. For 2023+ we derive rank
    from `grade` (ties broken by the order ESPN lists them) and flag it.
  * Unofficial API: cache results, ~1 req/s, internal research use only.
"""

from __future__ import annotations

import re
import time
from functools import lru_cache

import httpx
import pandas as pd

from app.config import get_settings

CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/womens-college-basketball"
COMMITTED = {"Verbal", "Signed", "Enrolled"}


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, headers={"User-Agent": get_settings().scrape_user_agent}, follow_redirects=True)


@lru_cache(maxsize=2048)
def team_name(team_ref: str) -> str | None:
    """Resolve a team $ref (cached; one call per team)."""
    m = re.search(r"/teams/(\d+)", team_ref or "")
    if not m:
        return None
    with _client() as c:
        r = c.get(f"{CORE}/teams/{m.group(1)}")
        time.sleep(get_settings().scrape_delay_seconds / 2)
        return r.json().get("location") if r.status_code == 200 else None


def _attr(item: dict, name: str) -> int | None:
    for a in item.get("attributes") or []:
        if a.get("name") == name and a.get("value") is not None:
            return int(a["value"])
    return None


def fetch_class(year: int, resolve_teams: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (recruits_df, scouting_reports_df) for one class."""
    with _client() as c:
        r = c.get(f"{CORE}/recruiting/{year}/athletes", params={"limit": 500})
        r.raise_for_status()
        items = r.json().get("items", [])

    rows, reports = [], []
    for order, it in enumerate(items):
        a = it.get("athlete") or {}
        hs = a.get("highSchool") or {}
        home = a.get("hometown") or {}
        committed = next((s for s in it.get("schools") or []
                          if (s.get("status") or {}).get("description") in COMMITTED), None)
        school = team_name(committed["team"]["$ref"]) if committed and resolve_teams else None
        rows.append({
            "source": "espn", "class_year": year,
            "rank": _attr(it, "rank"), "grade": it.get("grade"),
            "name": a.get("fullName"), "position": (a.get("position") or {}).get("abbreviation"),
            "height_in": int(a["height"]) if a.get("height") else None,
            "hometown": ", ".join(x for x in [home.get("city") or (hs.get("address") or {}).get("city"),
                                              home.get("stateAbbreviation")] if x),
            "state": home.get("stateAbbreviation") or (hs.get("address") or {}).get("stateAbbreviation"),
            "high_school": hs.get("name"), "committed_school": school,
            "espn_recruit_id": a.get("id"), "espn_athlete_id": a.get("alternateId"),
            "_order": order,
        })
        for an in it.get("analysis") or []:
            txt = re.sub(r"<[^>]+>", " ", an.get("text") or "")
            reports.append({"espn_recruit_id": a.get("id"), "class_year": year, "text": re.sub(r"\s+", " ", txt).strip()})

    df = pd.DataFrame(rows)
    if df.empty:
        return df, pd.DataFrame(reports)
    df["rank_derived"] = df["rank"].isna().mean() > 0.5
    if df["rank_derived"].iloc[0]:
        # 2023+: no explicit ranks -> grade desc, ESPN listing order as tiebreak
        df = df.sort_values(["grade", "_order"], ascending=[False, True])
        df["rank"] = range(1, len(df) + 1)
    df["stars"] = pd.cut(df["grade"], [0, 89, 92, 95, 100], labels=[2, 3, 4, 5]).astype("Int64")
    return df.drop(columns="_order"), pd.DataFrame(reports)
