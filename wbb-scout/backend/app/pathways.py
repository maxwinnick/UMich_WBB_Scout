"""Reads over the pathways tables (grassroots circuits, high school, WNBA) and the per-person summary.

A person is a Synergy career id: the same id as a D1 player page and as an international player page, so one
profile can show her circuit summers, her high-school seasons, college, national team, club and WNBA lines.
"""

from __future__ import annotations

import re

import pandas as pd

from app.db import connect, query_df, upsert_df
from app.etl.matching import norm_name
from app.intl_model import _name_filter, fold

LEVEL_LABEL = {"pro": "WNBA", "club": "Club", "college": "College", "juco": "Junior college", "grassroots": "Grassroots",
               "high_school": "High school"}
# which level names a person best when she has several: the highest she has reached
LEVEL_RANK = ["pro", "club", "college", "juco", "grassroots", "high_school"]


def top_level(levels: str | None) -> str:
    have = set(str(levels or "").split(","))
    return next((lv for lv in LEVEL_RANK if lv in have), "")
_PERSON = "(SELECT player_id, min(career_id) AS career_id FROM syn_path_careers GROUP BY 1)"


def age_group(division: str | None, team_name: str | None = None) -> int | None:
    """17 from '17U', 'Girls EYBL 16U' or a team called 'Tennessee Flight 17U' (None when no age group is named)."""
    for text in (division, team_name):
        m = re.search(r"\b(1[0-7])\s?U\b", str(text or ""), re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def class_year(season_year: int | None, division: str | None, team_name: str | None = None) -> int | None:
    """Earliest HS graduation year an age group allows: 17U in summer 2025 -> class of 2026 (later if she plays up)."""
    age = age_group(division, team_name)
    return None if age is None or season_year is None or pd.isna(season_year) else int(season_year) + 18 - age


def build_players() -> int:
    """Rebuild path_players: one row per person with a pathways line, her D1 link and (by name) her ESPN ranking."""
    b = query_df(f"""
        SELECT coalesce(k.career_id, b.player_id) AS person_id, b.player_id, b.name, b.level, b.league_name, b.team_name,
               b.division, b.season_year, b.season_id, b.games
        FROM syn_path_box b LEFT JOIN {_PERSON} k USING (player_id)""")
    if b.empty:
        with connect() as con:
            con.execute("DELETE FROM path_players")
        return 0
    b = b.sort_values(["season_year", "games"])
    g = b.groupby("person_id")
    out = pd.DataFrame({
        "name": g["name"].last(), "levels": g["level"].agg(lambda x: ",".join(sorted(set(x)))),
        "last_league": g["league_name"].last(), "last_team": g["team_name"].last(), "last_division": g["division"].last(),
        "last_year": g["season_year"].max(), "seasons": g["season_id"].nunique(), "games": g["games"].sum(),
    })
    gr = b[b["level"] == "grassroots"].copy()
    gr["cls"] = [class_year(y, d, t) for y, d, t in zip(gr["season_year"], gr["division"], gr["team_name"])]
    # an age group caps her age, so each summer gives the earliest class she can be in: the latest of those is the estimate
    out["est_class_year"] = gr.dropna(subset=["cls"]).groupby("person_id")["cls"].max()

    # D1 link: she is a D1 person herself, or one of her career's player ids is mapped to one
    d1 = set(query_df("""SELECT DISTINCT coalesce(m.career_id, s.player_id) AS p FROM syn_player_seasons s
                         LEFT JOIN syn_player_map m USING (player_id)""")["p"])
    via = query_df("""SELECT DISTINCT c.career_id AS person_id, m.career_id AS d1 FROM syn_path_careers c
                      JOIN syn_player_map m USING (player_id)""")
    via = via[via["d1"].isin(d1)].drop_duplicates("person_id").set_index("person_id")["d1"]
    out["d1_player_id"] = [p if p in d1 else via.get(p) for p in out.index]

    # ESPN recruit: same normalized name, a class within a year of the one her age groups imply (or a D1 link that
    # ESPN already has), and nobody else in the pathways data competing for that recruit
    rec = query_df("""SELECT r.name, r.class_year, r.rank, coalesce(m.career_id, r.synergy_player_id) AS person
                      FROM recruits r LEFT JOIN syn_player_map m ON m.player_id = r.synergy_player_id
                      WHERE r.source = 'espn'""")
    if not rec.empty:
        rec["n"] = rec["name"].map(norm_name)
        cand = out.reset_index().assign(n=lambda d: d["name"].map(norm_name)).merge(rec, on="n", suffixes=("", "_r"))
        linked = cand["person"].notna() & (cand["person"] == cand["d1_player_id"])
        near = cand["est_class_year"].notna() & (cand["class_year"] - cand["est_class_year"]).between(-1, 2)  # plays up, not down
        fresh = cand["person"].isna() & cand["d1_player_id"].isna() & near
        cand = cand[linked | fresh]
        cand = cand[~cand.duplicated(["n", "class_year"], keep=False) & ~cand.duplicated("person_id", keep=False)]
        cand = cand.set_index("person_id")
        out["recruit_class_year"] = cand["class_year"]
        out["recruit_rank"] = cand["rank"]
        out["recruit_name"] = cand["name_r"]
    out.index.name = "person_id"
    out = out.reset_index()
    cols = list(query_df("SELECT * FROM path_players LIMIT 0").columns)
    with connect() as con:
        con.execute("DELETE FROM path_players")
        upsert_df(con, "path_players", out[[c for c in cols if c in out.columns]])
    return len(out)


def find_person(key: str) -> str | None:
    """Person id, D1 person id, or any Synergy player id of hers -> person id."""
    r = query_df("SELECT person_id FROM path_players WHERE person_id = ? OR d1_player_id = ? LIMIT 1", [key, key])
    if r.empty:
        r = query_df("""SELECT p.person_id FROM syn_path_careers c JOIN path_players p ON p.person_id = c.career_id
                        WHERE c.player_id = ? LIMIT 1""", [key])
    return None if r.empty else r["person_id"].iloc[0]


def lines(person_id: str) -> pd.DataFrame:
    """Her season lines, newest first, with Synergy's projection for that season beside the actual numbers."""
    return query_df("""
        SELECT b.level, b.league_abbr, b.league_name, b.season_name, b.season_year, b.season_id, b.player_id, b.team_name,
               b.division, b.tier, b.games, b.minutes, b.points, b.off_reb + b.def_reb AS rebounds, b.assists, b.steals, b.blocks,
               b.turnovers, b.fgm, b.fga, b.fg3m, b.fg3a, b.ftm, b.fta, b.possessions, b.ppp, b.shot_quality, b.shot_making,
               b.offensive_role,
               round(b.points / nullif(2 * (b.fga + 0.44 * b.fta), 0), 3) AS ts,
               p.points AS proj_points, p.ppp AS proj_ppp, p.fg3_pct AS proj_fg3_pct,
               -- a D1 season the main database already shows in full on her player page
               EXISTS (SELECT 1 FROM syn_player_seasons d WHERE d.player_id = b.player_id AND d.season_id = b.season_id) AS in_d1_log
        FROM syn_path_box b LEFT JOIN syn_path_projections p USING (player_id, season_id)
        WHERE b.player_id = ? OR b.player_id IN (SELECT player_id FROM syn_path_careers WHERE career_id = ?)
        ORDER BY b.season_year DESC, b.games DESC""", [person_id, person_id])


def play_types(player_id: str, season_id: str) -> pd.DataFrame:
    return query_df("""SELECT play_type, possessions, points, ppp, time_pct, ppp_rank, fgm, fga, fg3m, fg3a, fta, turnovers
                       FROM syn_path_play_types WHERE player_id = ? AND season_id = ? AND possessions > 0
                       ORDER BY possessions DESC""", [player_id, season_id])


def comps(player_id: str, season_id: str) -> pd.DataFrame:
    """Synergy's comparable players for that season: WNBA role models first, then league comps."""
    return query_df("""SELECT category, rank, comp_player_id, comp_name, comp_league, comp_season, round(score, 1) AS score
                       FROM syn_path_comps WHERE player_id = ? AND season_id = ? AND rank <= 6
                         AND comp_player_id IS DISTINCT FROM ?      -- Synergy lists a player among her own league comps
                       ORDER BY (category = 'TopWNBARoleModels') DESC, category, rank""", [player_id, season_id, player_id])


def player(key: str) -> dict | None:
    pid = find_person(key)
    if not pid:
        return None
    row = query_df("SELECT * FROM path_players WHERE person_id = ?", [pid])
    ln = lines(pid)
    if row.empty or ln.empty:
        return None
    # the headline season is her latest one with a real sample: a one-game showcase line says little
    real = ln[(ln["games"].fillna(0) >= 5) & ~ln["in_d1_log"].astype(bool)]
    real = real if not real.empty else ln[ln["games"].fillna(0) >= 5]
    top = (real if not real.empty else ln).sort_values(["season_year", "games"], ascending=False).iloc[0]
    return {"player": row.iloc[0].to_dict(), "lines": ln, "headline": top.to_dict(), "comps": comps(top["player_id"], top["season_id"]),
            "play_types": play_types(top["player_id"], top["season_id"]),
            "play_types_of": f"{top['league_name']} {top['season_name']}"}


def search(q: str, limit: int = 10, no_d1_only: bool = False) -> pd.DataFrame:
    if not fold(q):
        return query_df("SELECT * FROM path_players LIMIT 0")
    cond, p = _name_filter(q)
    if no_d1_only:
        cond += " AND d1_player_id IS NULL"
    # a non-D1 college player is a real hit, but she should not crowd out a prospect or a pro of the same name
    return query_df(f"""SELECT * FROM path_players WHERE {cond}
                        ORDER BY (levels IN ('college', 'juco')) ASC, last_year DESC, games DESC LIMIT ?""", p + [limit])


def summary() -> pd.DataFrame:
    """Players per league season, and how many of them reached D1 in this database."""
    return query_df(f"""
        SELECT b.level, b.league_name, b.season_name, b.season_year, count(*) AS players,
               count(pp.d1_player_id) AS reached_d1
        FROM syn_path_box b LEFT JOIN {_PERSON} k USING (player_id)
        LEFT JOIN path_players pp ON pp.person_id = coalesce(k.career_id, b.player_id)
        GROUP BY ALL ORDER BY b.level, b.league_name, b.season_year""")


def recruit_circuit() -> pd.DataFrame:
    """Per person with a grassroots line: her page id and her latest summer (the one a recruiting board wants beside an
    ESPN ranking). Keyed two ways, because a recruit is either linked to a D1 person or matched by name and class."""
    return query_df(f"""
        WITH lines AS (
            SELECT coalesce(k.career_id, b.player_id) AS person_id, b.*,
                   row_number() OVER (PARTITION BY coalesce(k.career_id, b.player_id)
                                      ORDER BY (b.games >= 5) DESC, b.season_year DESC, b.games DESC) AS rn
            FROM syn_path_box b LEFT JOIN {_PERSON} k USING (player_id) WHERE b.level = 'grassroots')
        SELECT pp.person_id, pp.d1_player_id, pp.recruit_name, pp.recruit_class_year,
               l.league_name AS circuit_league, l.season_year AS circuit_year, l.team_name AS circuit_team, l.games AS circuit_games,
               round(l.points / nullif(l.games, 0), 1) AS circuit_ppg, round(l.ppp, 2) AS circuit_ppp,
               l.offensive_role AS circuit_role, round(p.points, 1) AS circuit_proj_ppg
        FROM path_players pp JOIN lines l ON l.person_id = pp.person_id AND l.rn = 1
        LEFT JOIN syn_path_projections p ON p.player_id = l.player_id AND p.season_id = l.season_id""")


def prospect_classes() -> list[int]:
    """Graduating classes that have not played a college season yet and have someone to show."""
    from app.config import current_season

    cur = current_season()
    df = query_df("""SELECT DISTINCT coalesce(recruit_class_year, est_class_year) AS c FROM path_players
                     WHERE d1_player_id IS NULL AND coalesce(recruit_class_year, est_class_year) >= ?
                     UNION SELECT DISTINCT class_year FROM recruits WHERE source = 'espn' AND class_year >= ?""", [cur, cur])
    return sorted(int(c) for c in df["c"].dropna() if cur <= c <= cur + 4)


def prospects(class_year: int, q: str | None = None, uncommitted: bool = False, limit: int = 400) -> pd.DataFrame:
    """The current recruiting board for one class: every ESPN-ranked recruit, plus every unranked player Synergy has on
    a grassroots circuit in that class, each with her latest summer and Synergy's own projection.

    ESPN-ranked players come first in rank order; the rest follow by Synergy's projected scoring, then by production."""
    espn = query_df("""SELECT name, class_year, rank, grade, position, height_in, hometown, state, high_school, aau_program,
                              aau_circuit, committed_school FROM recruits
                       WHERE source = 'espn' AND class_year = ? AND synergy_player_id IS NULL""", [class_year])
    espn = espn.sort_values("rank").drop_duplicates("name")
    c = recruit_circuit()
    pp = query_df("""SELECT person_id, name, est_class_year, recruit_class_year, recruit_name, last_team, last_league, levels
                     FROM path_players WHERE d1_player_id IS NULL AND coalesce(recruit_class_year, est_class_year) = ?""", [class_year])
    pp = pp.merge(c.drop(columns=["d1_player_id", "recruit_name", "recruit_class_year"]), on="person_id", how="left")
    ranked = espn.merge(pp.dropna(subset=["recruit_name"]).drop(columns=["name"]), left_on="name", right_on="recruit_name", how="left")
    ranked["source"] = "ESPN"
    rest = pp[pp["recruit_name"].isna() & pp["circuit_games"].fillna(0).ge(3)].copy()
    rest["class_year"], rest["source"] = class_year, "Synergy"
    rest["aau_program"] = rest["circuit_team"]
    out = pd.concat([ranked, rest], ignore_index=True)
    out["page_id"] = out["person_id"]
    out["class_from_age_group"] = out["recruit_class_year"].isna() & out["est_class_year"].notna()
    if q and fold(q):
        from app.search import name_match

        hit = name_match(out["name"], q)
        for col in ("committed_school", "high_school", "aau_program", "circuit_team"):
            hit |= name_match(out[col].fillna(""), q)
        out = out[hit]
    if uncommitted:
        out = out[out["committed_school"].isna() | (out["committed_school"] == "")]
    out = out.sort_values(["rank", "circuit_proj_ppg", "circuit_ppg"], ascending=[True, False, False], na_position="last")
    keep = ["name", "page_id", "source", "class_year", "class_from_age_group", "rank", "grade", "position", "height_in", "hometown",
            "state", "high_school", "aau_program", "committed_school", "circuit_league", "circuit_year", "circuit_team",
            "circuit_games", "circuit_ppg", "circuit_ppp", "circuit_role", "circuit_proj_ppg"]
    return out[[k for k in keep if k in out]].head(limit)
