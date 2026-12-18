"""Eligibility engine: seasons used / left and next-season status, from official rosters + Synergy.

NCAA D1 rule as modeled: 4 seasons of competition within a 5-year clock that starts at full-time
enrollment. The 2020-21 COVID blanket waiver: that season counts toward neither. A season with
<= 4 games (Synergy) or with no games while on the roster is a redshirt season (clock runs,
competition doesn't). Medical hardships and individual waivers are invisible to us.

Entry year (season_year of the freshman fall) comes from, in order: the ESPN recruiting class
(class_year + 1), the earliest official-roster academic year (season - class index - redshirt),
or the first Synergy season when it isn't the first season in the data.

Status after season Y at team T (what happens in Y+1):
  Returning        on T's Y+1 official roster (or Synergy Y+1 at T)
  Transferred      on another D1 roster / Synergy team in Y+1 (or a Y+1 roster lists T as previous school)
  Out of eligibility  not back and no eligibility left
  Departed         T's Y+1 roster is known, she isn't on it, and isn't elsewhere
  Unknown          Y+1 rosters aren't known yet (projection: see `eligibility_left`)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import duckdb
import pandas as pd

from app.db import query_df

COVID_YEAR = 2021
MAX_SEASONS = 4
CLOCK_YEARS = 5
REDSHIRT_MAX_GAMES = 4
FIRST_DATA_YEAR = 2020  # first Synergy season (2019-20)
CLASS_INDEX = {"Fr": 0, "So": 1, "Jr": 2, "Sr": 3, "Gr": 4}


@dataclass
class Season:
    year: int
    team_id: str | None = None
    games: int | None = None           # Synergy games that season (any team); None = no box score
    on_roster: bool = False
    class_code: str | None = None
    redshirt_label: bool = False
    previous_school: str | None = None


@dataclass
class Result:
    entry_year: int | None
    entry_source: str | None
    seasons_used: int | None
    clock_used: int | None
    eligibility_left: int | None
    covid: bool
    evidence: list[str] = field(default_factory=list)


def entry_year(seasons: list[Season], recruit_class: int | None = None) -> tuple[int | None, str | None, str]:
    """(entry season_year, source, evidence)."""
    if recruit_class:
        return int(recruit_class) + 1, "recruit", f"ESPN recruiting class {int(recruit_class)}"
    rows = sorted((s for s in seasons if s.on_roster and s.class_code), key=lambda s: s.year)
    exact = [s for s in rows if s.class_code != "Gr"]
    if exact:
        s = exact[0]
        e = s.year - CLASS_INDEX[s.class_code] - int(s.redshirt_label)
        # a COVID-year senior relisted as "Sr." would push the estimate late: take the earliest implied entry
        e = min([e] + [x.year - CLASS_INDEX[x.class_code] - int(x.redshirt_label) for x in exact[1:]])
        label = f"{'R-' if s.redshirt_label else ''}{s.class_code}"
        return e, "roster", f"{label} on the {s.year - 1}-{str(s.year)[-2:]} official roster"
    played = sorted(s.year for s in seasons if s.games)
    if rows:  # only graduate labels: she has a degree, so at least her 4th year (often a 5th)
        s = rows[0]
        e = s.year - 3
        if played and FIRST_DATA_YEAR < played[0] <= e:
            return played[0], "synergy", f"first D1 box score {played[0] - 1}-{str(played[0])[-2:]} (Gr label from {s.year - 1}-{str(s.year)[-2:]})"
        return e, "roster_gr", f"Gr on the {s.year - 1}-{str(s.year)[-2:]} roster (entry year is a lower bound)"
    if played and played[0] > FIRST_DATA_YEAR:
        return played[0], "synergy", f"first D1 box score {played[0] - 1}-{str(played[0])[-2:]}"
    return None, None, "entry year unknown (playing before our data starts, no official roster)"


def compute(seasons: list[Season], through: int, recruit_class: int | None = None, current_year: int | None = None) -> Result:
    """Eligibility after season `through`. `current_year` = a season in progress (on roster counts as used)."""
    by_year = {s.year: s for s in seasons}
    e, src, why = entry_year(seasons, recruit_class)
    ev = [why]
    if e is None or e > through:
        return Result(e, src, None, None, None, False, ev)
    covid = e <= COVID_YEAR <= through
    redshirt_flag = any(s.redshirt_label for s in seasons if s.year <= through)
    used = clock = 0
    in_data_redshirt = False
    pre_data = 0
    for y in range(e, through + 1):
        if y == COVID_YEAR:
            ev.append("2020-21 COVID year not counted")
            continue
        clock += 1
        s = by_year.get(y)
        if y < FIRST_DATA_YEAR:
            pre_data += 1
            continue
        if s and s.games is not None and s.games > REDSHIRT_MAX_GAMES:
            used += 1
        elif current_year is not None and y == current_year and s and s.on_roster:
            used += 1
            ev.append(f"{y - 1}-{str(y)[-2:]} in progress (counted)")
        elif s and (s.on_roster or s.games):
            in_data_redshirt = True
            ev.append(f"{y - 1}-{str(y)[-2:]} redshirt ({s.games or 0} games)")
        else:
            # no D1 roster or box score: assume she played elsewhere (JUCO / D2 / NAIA seasons count too)
            used += 1
            ev.append(f"{y - 1}-{str(y)[-2:]} no D1 record (assumed played elsewhere)")
    if pre_data:
        used += pre_data - (1 if redshirt_flag and not in_data_redshirt else 0)
        ev.append(f"{pre_data} season(s) before 2019-20 assumed played" + (" (one redshirt)" if redshirt_flag and not in_data_redshirt else ""))
    if used > MAX_SEASONS:
        ev.append(f"records imply {used} seasons: a waiver or a redshirt we can't see")
        used = MAX_SEASONS
    left = max(0, min(MAX_SEASONS - used, CLOCK_YEARS - clock))
    ev.append(f"{used} of {MAX_SEASONS} seasons used, {clock} of {CLOCK_YEARS} clock years")
    return Result(e, src, used, clock, left, covid, ev)


# ---------------------------------------------------------------------------
# Data assembly
# ---------------------------------------------------------------------------

def _version() -> float:
    from app.analytics import data_version

    return data_version()


@lru_cache(maxsize=2)
def _frames(_v: float) -> dict[str, pd.DataFrame]:
    try:
        roster = query_df("SELECT * FROM official_rosters")
    except duckdb.CatalogException:  # schema 030 never applied to this database: no roster data
        return {k: pd.DataFrame() for k in ("roster", "cov", "syn", "rec")} | {
            "alias": pd.DataFrame(columns=["alias_id", "person_id"]),
            "teams": query_df("SELECT team_id, full_name FROM syn_teams")}
    cov = query_df("SELECT team_id, season_year, status FROM roster_coverage")
    # person = Synergy career, merged further where official rosters show two careers are one player
    syn = query_df("""SELECT coalesce(a.person_id, coalesce(m.career_id, p.player_id)) AS person_id, p.player_id,
                             p.season_year, p.name, p.team_id, p.team_name, p.games, p.minutes
                      FROM syn_player_seasons p LEFT JOIN syn_player_map m USING (player_id)
                      LEFT JOIN roster_person_alias a ON a.alias_id = coalesce(m.career_id, p.player_id)""")
    rec = query_df("""SELECT coalesce(a.person_id, coalesce(m.career_id, r.synergy_player_id)) AS person_id,
                             min(r.class_year) AS class_year
                      FROM recruits r LEFT JOIN syn_player_map m ON m.player_id = r.synergy_player_id
                      LEFT JOIN roster_person_alias a ON a.alias_id = coalesce(m.career_id, r.synergy_player_id)
                      WHERE r.synergy_player_id IS NOT NULL AND r.source <> 'demo' GROUP BY 1""")
    alias = query_df("SELECT alias_id, person_id FROM roster_person_alias")
    teams = query_df("SELECT team_id, full_name FROM syn_teams")
    return {"roster": roster, "cov": cov, "syn": syn, "rec": rec, "teams": teams, "alias": alias}


def frames() -> dict[str, pd.DataFrame]:
    return _frames(_version())


def _season_lists(f: dict[str, pd.DataFrame]) -> dict[str, list[Season]]:
    out: dict[str, dict[int, Season]] = {}
    g = f["syn"].groupby(["person_id", "season_year"]).agg(games=("games", "sum"),
                                                            team_id=("team_id", "last")).reset_index()
    for r in g.itertuples():
        out.setdefault(r.person_id, {})[int(r.season_year)] = Season(int(r.season_year), r.team_id, int(r.games))
    ro = f["roster"].dropna(subset=["person_id"])
    for r in ro.itertuples():
        s = out.setdefault(r.person_id, {}).setdefault(int(r.season_year), Season(int(r.season_year), r.team_id))
        s.on_roster = True
        s.team_id = s.team_id or r.team_id
        s.class_code = r.class_code if isinstance(r.class_code, str) else None
        s.redshirt_label = bool(r.redshirt) if r.redshirt is not None and r.redshirt == r.redshirt else False
        s.previous_school = r.previous_school if isinstance(r.previous_school, str) else None
    return {p: sorted(d.values(), key=lambda s: s.year) for p, d in out.items()}


@lru_cache(maxsize=2)
def _table(_v: float) -> pd.DataFrame:
    """One row per person-season (team = where she played / was rostered): eligibility after it + next status."""
    from app.etl.ingest_rosters import CURRENT

    f = _frames(_v)
    if f["roster"].empty:
        return pd.DataFrame()
    lists = _season_lists(f)
    rec = f["rec"].set_index("person_id")["class_year"].to_dict()
    covered = {(r.team_id, int(r.season_year)) for r in f["cov"].itertuples() if r.status == "found"}
    seasons_with_rosters = {y for _, y in covered}
    syn_team = {(r.person_id, int(r.season_year)): r.team_id for r in f["syn"].itertuples()}
    ro = f["roster"]
    linked = ro.dropna(subset=["person_id"])
    ro_team = {(r.person_id, int(r.season_year)): r.team_id for r in linked.itertuples()}
    ro_raw = {(r.person_id, int(r.season_year)): r.academic_year_raw for r in linked.itertuples()}
    tname = f["teams"].set_index("team_id")["full_name"].to_dict()
    rows = []
    for pid, ss in lists.items():
        for s in ss:
            y = s.year
            team = ro_team.get((pid, y)) or syn_team.get((pid, y)) or s.team_id
            res = compute(ss, y, rec.get(pid), current_year=CURRENT)
            nxt_team = ro_team.get((pid, y + 1)) or syn_team.get((pid, y + 1))
            ev = list(res.evidence)
            if nxt_team == team:
                status = "Returning"
                ev.append(f"on the {y}-{str(y + 1)[-2:]} " + ("official roster" if (pid, y + 1) in ro_team else "box scores"))
            elif nxt_team:
                status = "Transferred"
                ev.append(f"{y}-{str(y + 1)[-2:]}: {tname.get(nxt_team, nxt_team)}")
            elif res.eligibility_left == 0:
                status = "Out of eligibility"
            elif (team, y + 1) in covered:
                status = "Departed"
                ev.append(f"not on the {y}-{str(y + 1)[-2:]} official roster")
            else:
                status = "Unknown"
                if y + 1 in seasons_with_rosters:
                    ev.append(f"{tname.get(team, team)} {y}-{str(y + 1)[-2:]} roster not available")
            rows.append({"person_id": pid, "season_year": y, "team_id": team, "class_code": s.class_code,
                         "academic_year_raw": ro_raw.get((pid, y)),
                         "redshirt": s.redshirt_label, "on_roster": s.on_roster, "games": s.games,
                         "entry_year": res.entry_year, "entry_source": res.entry_source,
                         "seasons_used": res.seasons_used, "clock_used": res.clock_used,
                         "eligibility_left": res.eligibility_left, "covid": res.covid,
                         "status": status, "next_team_id": nxt_team if status == "Transferred" else None,
                         "next_team": tname.get(nxt_team) if status == "Transferred" else None,
                         "evidence": ev})
    return pd.DataFrame(rows)


def table() -> pd.DataFrame:
    return _table(_version())


def for_team(team_id: str, season_year: int) -> dict[str, dict]:
    """person_id -> eligibility row for a team-season ({} when no official-roster data)."""
    t = table()
    if t.empty:
        return {}
    x = t[(t["team_id"] == team_id) & (t["season_year"] == season_year)]
    out = {r["person_id"]: r for r in x.to_dict("records")}
    # callers key on Synergy career ids: expose merged careers under their original ids too
    for a in frames()["alias"].itertuples():
        if a.person_id in out and a.alias_id not in out:
            out[a.alias_id] = out[a.person_id]
    return out


def for_person(person_id: str) -> list[dict]:
    t = table()
    if t.empty:
        return []
    al = frames()["alias"]
    person_id = dict(zip(al["alias_id"], al["person_id"])).get(person_id, person_id)
    return t[t["person_id"] == person_id].sort_values("season_year").to_dict("records")


def _resolve_team(team: str) -> str | None:
    teams = frames()["teams"]
    if team in set(teams["team_id"]):
        return team
    from app.etl.matching import norm_school  # handles UConn / Texas / Miami (FL) style aliases

    q = norm_school(team)
    names = teams["full_name"].fillna("").map(norm_school)
    hit = teams[names == q]
    if hit.empty:  # "Michigan" -> "Michigan Wolverines", not "Central Michigan Chippewas"
        hit = teams[names.str.startswith(q + " ")]
    if hit.empty:
        hit = teams[names.str.contains(q, regex=False)]
    if hit.empty:
        return None
    return hit.assign(_len=hit["full_name"].str.len()).sort_values("_len")["team_id"].iloc[0]


def team_eligibility(team: str, season_year: int) -> list[dict]:
    """Every official-roster player for a team-season (linked or not) with eligibility after that season."""
    tid = _resolve_team(team)
    if tid is None:
        return []
    ro = frames()["roster"]
    ro = ro[(ro["team_id"] == tid) & (ro["season_year"] == season_year)]
    elig = for_team(tid, season_year)
    out = []
    for r in ro.to_dict("records"):
        e = elig.get(r.get("person_id")) if isinstance(r.get("person_id"), str) else None
        if e is None:  # unlinked: label-only estimate
            s = Season(season_year, tid, None, True, r.get("class_code"), bool(r.get("redshirt")))
            res = compute([s], season_year, current_year=season_year)
            e = {"seasons_used": res.seasons_used, "eligibility_left": res.eligibility_left, "status": "Unknown",
                 "evidence": res.evidence + ["not linked to a Synergy player"], "entry_year": res.entry_year}
        out.append({"name": r["name"], "number": r.get("number"), "class_code": r.get("class_code"),
                    "academic_year_raw": r.get("academic_year_raw"), "person_id": r.get("person_id"), **{
                        k: e.get(k) for k in ("seasons_used", "eligibility_left", "status", "evidence", "entry_year",
                                              "next_team")}})
    return out
