"""Official rosters vs. other sources: coverage numbers and field conflicts for the data-quality page.

Every check returns plain dicts:
    {person_id, name, team_id, team, season_year, field, official, other, other_source, detail, severity}
`all_conflicts()` concatenates them; each function can be called on its own.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import pandas as pd
from rapidfuzz import fuzz

from app.db import query_df
from app.eligibility import CLASS_INDEX, COVID_YEAR, _version


@lru_cache(maxsize=2)
def _linked(_v: float) -> pd.DataFrame:
    """Each linked person's most recent official-roster row (+ team name)."""
    r = query_df("""SELECT o.*, t.full_name AS team FROM official_rosters o LEFT JOIN syn_teams t USING (team_id)
                    WHERE o.person_id IS NOT NULL""")
    return r


def _latest(df: pd.DataFrame) -> pd.DataFrame:
    return df.sort_values("season_year").drop_duplicates("person_id", keep="last")


def _row(r, field: str, official, other, source: str, detail: str, severity: str = "warn") -> dict:
    return {"person_id": r.person_id, "name": r.name, "team_id": r.team_id, "team": r.team,
            "season_year": int(r.season_year), "field": field, "official": official, "other": other,
            "other_source": source, "detail": detail, "severity": severity}


def _ascii(s: str | None) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


def _city(s: str | None) -> str:
    s = _ascii(s).split("/")[0].split(",")[0].lower()
    return re.sub(r"[^a-z ]", "", s.replace("st.", "saint").replace("ft.", "fort")).strip()


def _school(s: str | None) -> str:
    s = (s or "").lower()
    for a in ("high school", "hs", "academy", "prep", "school", "the "):
        s = s.replace(a, " ")
    return re.sub(r"[^a-z ]", "", s).strip()


def _espn_people() -> pd.DataFrame:
    """person_id -> ESPN athlete (via the same ESPN<->Synergy match the pipelines page uses)."""
    from app.pipelines import _match

    person, _ = _match(_version())
    ea = query_df("SELECT espn_athlete_id, city, state, country, height_in AS espn_height FROM espn_athletes")
    return person.rename(columns={"player_id": "person_id"}).merge(ea, on="espn_athlete_id")


def _recruit_people() -> pd.DataFrame:
    return query_df("""SELECT coalesce(m.career_id, r.synergy_player_id) AS person_id, r.class_year, r.height_in AS r_height,
                              r.hometown AS r_hometown, r.high_school AS r_high_school, r.rank
                       FROM recruits r LEFT JOIN syn_player_map m ON m.player_id = r.synergy_player_id
                       WHERE r.synergy_player_id IS NOT NULL AND r.source <> 'demo'""").drop_duplicates("person_id")


def height_conflicts(espn_tol: int = 2, recruit_tol: int = 3) -> list[dict]:
    """Official listed height vs ESPN athlete height (>= 2 in) and ESPN recruit height (>= 3 in)."""
    ro = _latest(_linked(_version()).dropna(subset=["height_in"]))
    out = []
    e = ro.merge(_espn_people().dropna(subset=["espn_height"]), on="person_id")
    for r in e.itertuples():
        if abs(r.height_in - r.espn_height) >= espn_tol:
            out.append(_row(r, "height_in", int(r.height_in), int(r.espn_height), "espn_athletes",
                            f"{abs(int(r.height_in - r.espn_height))} in apart"))
    rc = ro.merge(_recruit_people().dropna(subset=["r_height"]), on="person_id")
    for r in rc.itertuples():
        if abs(r.height_in - r.r_height) >= recruit_tol:
            out.append(_row(r, "height_in", int(r.height_in), int(r.r_height), "recruits",
                            f"{abs(int(r.height_in - r.r_height))} in apart (recruiting height)", "info"))
    return out


def hometown_conflicts() -> list[dict]:
    """Official hometown city vs ESPN recruit hometown (warn) and ESPN athlete birthplace (info)."""
    ro = _latest(_linked(_version()).dropna(subset=["hometown"]))
    out = []
    e = ro.merge(_espn_people().dropna(subset=["city"]), on="person_id")
    for r in e.itertuples():
        a, b = _city(r.hometown), _city(r.city)
        if a and b and fuzz.partial_ratio(a, b) < 85:
            # espn_athletes.city is ESPN's birthPlace, which often isn't the hometown: informational
            out.append(_row(r, "hometown", r.hometown, ", ".join(x for x in (r.city, r.state) if isinstance(x, str)),
                            "espn_athletes", "different city (ESPN birthplace)", "info"))
    rc = ro.merge(_recruit_people().dropna(subset=["r_hometown"]), on="person_id")
    for r in rc.itertuples():
        a, b = _city(r.hometown), _city(r.r_hometown)
        if a and b and fuzz.partial_ratio(a, b) < 85:
            out.append(_row(r, "hometown", r.hometown, r.r_hometown, "recruits", "different city"))
    return out


def high_school_conflicts() -> list[dict]:
    """Official high school vs ESPN recruit high school."""
    ro = _linked(_version()).dropna(subset=["high_school"])
    ro = ro.sort_values("season_year").drop_duplicates("person_id")  # earliest listing is closest to recruitment
    out = []
    for r in ro.merge(_recruit_people().dropna(subset=["r_high_school"]), on="person_id").itertuples():
        a, b = _school(r.high_school), _school(r.r_high_school)
        if a and b and fuzz.token_set_ratio(a, b) < 70:
            out.append(_row(r, "high_school", r.high_school, r.r_high_school, "recruits", "different school", "info"))
    return out


def class_year_conflicts() -> list[dict]:
    """Official class label vs years since the ESPN recruiting class.

    Years in college at season Y = Y - class_year. A Fr in year 1 -> index 0. Redshirts and the COVID
    year can push the label up to 2 behind (index = years-1 .. years-3); ahead of it, or further behind,
    is flagged."""
    ro = _linked(_version()).dropna(subset=["class_code"])
    out = []
    for r in ro.merge(_recruit_people(), on="person_id").itertuples():
        yrs = int(r.season_year) - int(r.class_year)  # 1 = freshman season
        if yrs < 1:
            continue
        idx = min(CLASS_INDEX[r.class_code], max(3, yrs - 1))  # "Gr." = has a degree: 4th year or later
        slack = 1 + int(int(r.class_year) + 1 <= COVID_YEAR <= int(r.season_year)) + int(bool(r.redshirt))
        expected = yrs - 1
        if idx > expected or (idx < expected - slack and r.class_code != "Gr"):
            out.append(_row(r, "class_code", r.academic_year_raw or r.class_code,
                            f"class of {int(r.class_year)} -> year {yrs}", "recruits",
                            f"label implies year {idx + 1 + int(bool(r.redshirt))}, recruiting class implies year {yrs}"))
    return out


def all_conflicts() -> list[dict]:
    out = []
    for f in (height_conflicts, hometown_conflicts, high_school_conflicts, class_year_conflicts):
        try:
            out += f()
        except Exception as e:  # noqa: BLE001 - one source missing shouldn't hide the others
            out.append({"field": f.__name__, "detail": f"check failed: {e}", "severity": "error"})
    return out


def coverage_summary() -> dict:
    """Team-season coverage (found / attempted) and link rate, overall and by season."""
    cov = query_df("SELECT * FROM roster_coverage")
    teams = query_df("""SELECT s.year AS season_year, count(DISTINCT t.team_id) AS d1_teams
                        FROM syn_team_seasons t JOIN syn_seasons s USING (season_id) GROUP BY 1""")
    ro = query_df("SELECT season_year, person_id FROM official_rosters")
    if cov.empty:
        return {"by_season": [], "team_seasons": 0, "found": 0, "coverage_pct": 0.0, "linked_pct": 0.0}
    g = cov.groupby("season_year").agg(teams=("team_id", "nunique"), found=("status", lambda s: int((s == "found").sum())),
                                       site=("source", lambda s: int((s == "site").sum())),
                                       wayback=("source", lambda s: int((s == "wayback").sum()))).reset_index()
    lk = ro.groupby("season_year").agg(players=("person_id", "size"), linked=("person_id", "count")).reset_index()
    g = g.merge(lk, on="season_year", how="left").merge(teams, on="season_year", how="left").fillna(0)
    g["linked_pct"] = (g["linked"] / g["players"].replace(0, 1) * 100).round(1)
    hist = ro[ro["season_year"] <= int(teams["season_year"].max())] if not teams.empty else ro
    # denominator = team-seasons the team was D1 (in Synergy); the current season counts every team
    d1 = query_df("""SELECT DISTINCT t.team_id, s.year AS season_year FROM syn_team_seasons t
                     JOIN syn_seasons s USING (season_id)""")
    last = int(d1["season_year"].max()) if not d1.empty else 0
    in_d1 = cov.merge(d1, on=["team_id", "season_year"], how="left", indicator=True)
    in_d1 = in_d1[(in_d1["_merge"] == "both") | (in_d1["season_year"] > last)]
    return {
        "d1_team_seasons": len(in_d1), "d1_found": int((in_d1["status"] == "found").sum()),
        "d1_coverage_pct": round(float((in_d1["status"] == "found").mean() * 100), 1) if len(in_d1) else 0.0,
        "by_season": [{k: (int(v) if isinstance(v, (int, float)) and k != "linked_pct" else v) for k, v in r.items()}
                      for r in g.to_dict("records")],
        "team_seasons": len(cov), "found": int((cov["status"] == "found").sum()),
        "coverage_pct": round(float((cov["status"] == "found").mean() * 100), 1),
        "players": len(ro), "linked_pct": round(float(ro["person_id"].notna().mean() * 100), 1) if len(ro) else 0.0,
        # seasons Synergy has box scores for (the current season's newcomers can't link yet)
        "linked_pct_synergy_seasons": round(float(hist["person_id"].notna().mean() * 100), 1) if len(hist) else 0.0,
    }


def coverage_table() -> list[dict]:
    """One row per team-season: status, source, players, linked (for the Data Sources grid)."""
    cov = query_df("""SELECT c.*, t.full_name AS team, t.conference FROM roster_coverage c
                      LEFT JOIN syn_teams t USING (team_id) ORDER BY t.full_name, c.season_year""")
    cov["fetched_at"] = cov["fetched_at"].astype(str)
    return cov.where(cov.notna(), None).to_dict("records")
