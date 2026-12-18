"""Link official-roster rows to Synergy people.

Blocked by team: first the same team + season (players who logged games), then the same team in
any season (redshirts, injured years, the current season before Synergy has it), then, for
newcomers, last season's D1 players anywhere (the transfer case; the roster's previous_school
must agree unless the name is a unique exact match). Names are
compared with `norm_name` + token-sort ratio; a Synergy player is assigned to at most one roster
row per team-season. person_id = Synergy career id (syn_player_map), else the per-school id.
"""

from __future__ import annotations

import re

import pandas as pd
from rapidfuzz import fuzz

from app.db import query_df
from app.etl.matching import norm_name as _norm_name
from app.etl.matching import norm_school, same_school

SAME_SEASON_BAR = 85
OTHER_SEASON_BAR = 92
TRANSFER_BAR = 90
_NICK = re.compile(r"""(?<!\w)(?:'[^']+'|"[^"]+"|“[^”]+”|‘[^’]+’|\([^)]*\))(?!\w)""")


def norm_name(s: str | None) -> str:
    """matching.norm_name without quoted / parenthesized nicknames: Chazadi 'Chit-Chat' Wright -> chazadi wright."""
    return " ".join(_norm_name(_NICK.sub(" ", s) if isinstance(s, str) else s).split())


def _synergy() -> pd.DataFrame:
    ps = query_df("""SELECT p.player_id, p.season_year, p.name, p.team_id, p.team_name, p.games, p.minutes,
                            coalesce(m.career_id, p.player_id) AS person_id
                     FROM syn_player_seasons p LEFT JOIN syn_player_map m USING (player_id)""")
    ps["n"] = ps["name"].map(norm_name)
    return ps


def _score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    s = fuzz.token_sort_ratio(a, b)
    # "Maddie Nolan" vs "Madison Nolan", maiden/married names: last name exact + first initial
    ta, tb = a.split(), b.split()
    if s < SAME_SEASON_BAR and len(ta) >= 2 and len(tb) >= 2 and ta[-1] == tb[-1] and ta[0][0] == tb[0][0]:
        s = max(s, 86 if (ta[0].startswith(tb[0][:3]) or tb[0].startswith(ta[0][:3])) else 80)
    return float(s)


def _best(name: str, pool: pd.DataFrame, used: set[str]) -> tuple[pd.Series | None, float]:
    best, score = None, 0.0
    for r in pool.itertuples():
        if r.player_id in used:
            continue
        s = _score(name, r.n)
        if s > score:
            best, score = r, s
    return best, score


def link_rows(df: pd.DataFrame, syn: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add person_id / synergy_player_id / link_score to roster rows (team_id, season_year, name)."""
    syn = _synergy() if syn is None else syn
    out = df.copy()
    out["person_id"], out["synergy_player_id"], out["link_score"] = None, None, None
    by_team = {k: g for k, g in syn.groupby("team_id")}
    for (team, year), grp in out.groupby(["team_id", "season_year"]):
        tpool = by_team.get(team)
        if tpool is None:
            continue
        same = tpool[tpool["season_year"] == year]
        other = tpool[tpool["season_year"] != year].sort_values("season_year").drop_duplicates("person_id", keep="last")
        used: set[str] = set()
        used_people: set[str] = set()
        names = {i: norm_name(n) for i, n in grp["name"].items()}
        # pass 1: same season, best scores first so a near-duplicate name can't steal a better match
        cands = []
        for i, n in names.items():
            for r in same.itertuples():
                s = _score(n, r.n)
                if s >= SAME_SEASON_BAR:
                    cands.append((s, i, r))
        for s, i, r in sorted(cands, key=lambda x: -x[0]):
            if out.at[i, "person_id"] is not None or r.player_id in used or r.person_id in used_people:
                continue
            out.loc[i, ["person_id", "synergy_player_id", "link_score"]] = [r.person_id, r.player_id, s]
            used.add(r.player_id)
            used_people.add(r.person_id)
        # pass 2: same team, other seasons (no box score this season)
        for i, n in names.items():
            if out.at[i, "person_id"] is not None:
                continue
            r, s = _best(n, other[~other["person_id"].isin(used_people)], set())
            if r is not None and s >= OTHER_SEASON_BAR:
                out.loc[i, ["person_id", "synergy_player_id", "link_score"]] = [r.person_id, r.player_id, s]
                used_people.add(r.person_id)
    _link_transfers(out, syn)
    return out


def _school_ok(prev: str | None, team_name: str) -> bool:
    if not isinstance(prev, str) or not prev:
        return False
    a, b = norm_school(prev), norm_school(team_name)
    return same_school(a, b) or same_school(b, a)


def _link_transfers(out: pd.DataFrame, syn: pd.DataFrame) -> None:
    """Unlinked newcomers vs. every D1 player of the previous season (in place)."""
    todo = out[out["person_id"].isna()]
    if todo.empty:
        return
    taken = {(t, y): set(g.dropna()) for (t, y), g in out.groupby(["team_id", "season_year"])["person_id"]}
    prev_by_year = {y: g for y, g in syn.groupby("season_year")}
    # people already placed on some roster that season can't also be the newcomer
    placed = {y: set(g.dropna()) for y, g in out.groupby("season_year")["person_id"]}
    for i, r in todo.iterrows():
        pool = prev_by_year.get(r["season_year"] - 1)
        if pool is None:
            continue
        n = norm_name(r["name"])
        last = n.split()[-1] if n else ""
        cand = pool[pool["n"].str.endswith(last)] if last else pool.iloc[0:0]
        if cand.empty:
            continue
        scored = [(_score(n, c.n), c) for c in cand.itertuples()]
        scored = [(s, c) for s, c in scored if s >= TRANSFER_BAR and c.person_id not in placed.get(r["season_year"], set())
                  and c.person_id not in taken.get((r["team_id"], r["season_year"]), set())]
        if not scored:
            continue
        by_school = [(s, c) for s, c in scored if _school_ok(r.get("previous_school"), c.team_name)]
        exact = [(s, c) for s, c in scored if s >= 99]
        people = {c.person_id for _, c in exact}
        pick = max(by_school, key=lambda x: x[0]) if by_school else (exact[0] if len(people) == 1 else None)
        if pick:
            s, c = pick
            out.loc[i, ["person_id", "synergy_player_id", "link_score"]] = [c.person_id, c.player_id, s]
            placed.setdefault(r["season_year"], set()).add(c.person_id)


def career_aliases(rows: pd.DataFrame, syn: pd.DataFrame | None = None) -> pd.DataFrame:
    """Synergy people that a roster's previous_school shows are the same player as a linked row.

    A linked row at team U in season Y names previous school P; a different Synergy person with the
    same name played at P before Y and has no seasons overlapping this person's -> alias."""
    syn = _synergy() if syn is None else syn
    seasons_of = syn.groupby("person_id")["season_year"].apply(set).to_dict()
    linked = rows.dropna(subset=["person_id", "previous_school"])
    out = {}
    for r in linked.drop_duplicates("person_id", keep="first").itertuples():
        n = norm_name(r.name)
        last = n.split()[-1] if n else ""
        if not last:
            continue
        mine = seasons_of.get(r.person_id, set()) | {int(r.season_year)}
        cand = syn[(syn["season_year"] < r.season_year) & (syn["person_id"] != r.person_id) & syn["n"].str.endswith(last)]
        for c in cand.drop_duplicates("person_id").itertuples():
            if c.person_id in out or _score(n, c.n) < TRANSFER_BAR or not _school_ok(r.previous_school, c.team_name):
                continue
            if seasons_of.get(c.person_id, set()) & mine:
                continue
            out[c.person_id] = {"alias_id": c.person_id, "person_id": r.person_id, "name": r.name,
                                "evidence": f"{int(r.season_year) - 1}-{str(int(r.season_year))[-2:]} roster lists previous school "
                                            f"{r.previous_school}; Synergy has her at {c.team_name} as a separate career"}
    return pd.DataFrame(out.values(), columns=["alias_id", "person_id", "name", "evidence"])
