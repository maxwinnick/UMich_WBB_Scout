"""Data-quality checks, issue triage, manual overrides and per-player data confidence.

Every check is a pure function `check_x(d: QAData) -> list[dict]` over plain DataFrames (tests build
QAData from synthetic rows). `run_checks()` loads the live tables, runs every check, merges the findings
into `qa_issues` (an issue's id is a hash of check + entity + discriminator, so Accept/Ignore decisions
survive re-runs), and recomputes `qa_confidence`.

Entities: `person` (Synergy career id, the id the Player page uses), `recruit` (ESPN recruit id),
`circuit_player` (league:player_id, a Synergy grassroots line), `dataset` (a table / ingest).

Overrides (`overrides` table) are applied by the analytics layer through `apply_overrides(df, entity_type)`.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

from app.db import connect, query_df, set_meta, upsert_df
from app.etl.matching import norm_name, norm_school, same_school

SEVERITIES = ("error", "warn", "info")
STATUSES = ("open", "accepted", "ignored")
PENALTY = {"error": 25, "warn": 10, "info": 3}
# ingest freshness: meta key -> (warn after days, error after days)
FRESHNESS = {
    "synergy_last_ingest": (14, 60),
    "espn_recruits_last_ingest": (60, 180),
    "espn_seasons_last_ingest": (30, 120),
    "pathways_last_ingest": (45, 180),   # Synergy grassroots circuits, high school, WNBA
}
ID_COLUMNS = {"person": "player_id", "recruit": "espn_recruit_id", "circuit_player": "player_id"}
HEIGHT_RANGE = (58, 81)  # inches; tallest D1 women ~6'8"-6'9"


@dataclass
class QAData:
    recruits: pd.DataFrame = field(default_factory=pd.DataFrame)       # ESPN recruits + person_id
    seasons: pd.DataFrame = field(default_factory=pd.DataFrame)        # person_id, season_year, name, team_name, games, minutes, height_in, points
    espn_athletes: pd.DataFrame = field(default_factory=pd.DataFrame)
    espn_seasons: pd.DataFrame = field(default_factory=pd.DataFrame)   # espn_athlete_id, season_year, name, team_name
    career: pd.DataFrame = field(default_factory=pd.DataFrame)         # person_id, league_abbr, season_year, team_name
    # Synergy grassroots-circuit lines: person_id (D1 person or None), person_name, player_id, name, league_abbr,
    # league_name, season_year, division, team_name, games, points, rebounds, fgm, fga, fg3m, fg3a, ftm, fta,
    # est_class_year (from the age group)
    pathways: pd.DataFrame = field(default_factory=pd.DataFrame)
    official_rosters: pd.DataFrame | None = None                       # WS-C; None when the table doesn't exist
    staff_resolved: pd.DataFrame | None = None                         # resolved coaching staffs; None when absent
    staff_seasons: pd.DataFrame | None = None                          # per team-season staff confidence
    meta: dict = field(default_factory=dict)
    now: pd.Timestamp = field(default_factory=lambda: pd.Timestamp.now(tz="UTC"))
    person_espn: pd.DataFrame | None = None                            # derived lazily

    def people(self) -> pd.DataFrame:
        s = self.seasons
        if s.empty:
            return pd.DataFrame(columns=["person_id", "name", "first_year", "last_year", "minutes"])
        return (s.sort_values("season_year").groupby("person_id")
                 .agg(name=("name", "last"), first_year=("season_year", "min"), last_year=("season_year", "max"),
                      minutes=("minutes", "sum"), first_team=("team_name", "first"))
                 .reset_index())


def issue(entity_type: str, entity_id, name, check: str, severity: str, key: str = "", **details) -> dict:
    entity_id = str(entity_id)
    iid = hashlib.sha1(f"{check}|{entity_type}|{entity_id}|{key}".encode()).hexdigest()[:16]
    return {"issue_id": iid, "entity_type": entity_type, "entity_id": entity_id,
            "entity_name": None if name is None or (isinstance(name, float) and np.isnan(name)) else str(name),
            "check_name": check, "severity": severity, "details": _jsonable(details)}


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if np.isnan(o) else round(float(o), 3)
    if isinstance(o, float) and np.isnan(o):
        return None
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    return o


def _str(x) -> str | None:
    return x if isinstance(x, str) and x.strip() else None


def person_espn_map(d: QAData) -> pd.DataFrame:
    """person_id -> espn_athlete_id. Exact for recruits that carry ESPN's college id (classes <= 2022);
    otherwise a unique same-season same-name pair (school breaks ties), as in app.pipelines._match."""
    if d.person_espn is not None:
        return d.person_espn
    parts = []
    r = d.recruits
    if not r.empty and "espn_athlete_id" in r:
        parts.append(r.dropna(subset=["person_id", "espn_athlete_id"])[["person_id", "espn_athlete_id"]].assign(how="recruit"))
    if not d.seasons.empty and not d.espn_seasons.empty:
        s = d.seasons[["person_id", "season_year", "name", "team_name"]].assign(n=lambda x: x["name"].map(norm_name))
        e = d.espn_seasons[["espn_athlete_id", "season_year", "name", "team_name"]].assign(n=lambda x: x["name"].map(norm_name))
        m = s.merge(e, on=["season_year", "n"], suffixes=("", "_e"))
        if not m.empty:
            m["school_ok"] = [same_school(norm_school(a), norm_school(b)) or same_school(norm_school(b), norm_school(a))
                              for a, b in zip(m["team_name_e"], m["team_name"])]
            m["dups"] = m.groupby(["person_id", "season_year"])["espn_athlete_id"].transform("nunique")
            m = m[(m["dups"] == 1) | m["school_ok"]]
            pm = (m.groupby(["person_id", "espn_athlete_id"]).size().reset_index(name="k")
                   .sort_values("k", ascending=False).drop_duplicates("person_id"))
            parts.append(pm[["person_id", "espn_athlete_id"]].assign(how="name"))
    out = pd.concat(parts, ignore_index=True).drop_duplicates("person_id") if parts else \
        pd.DataFrame(columns=["person_id", "espn_athlete_id", "how"])
    out["espn_athlete_id"] = out["espn_athlete_id"].astype(str)
    d.person_espn = out
    return out


# ---- checks ------------------------------------------------------------------

def check_duplicate_people(d: QAData) -> list[dict]:
    out = []
    # (a) one person under two Synergy career ids: same name, back-to-back non-overlapping careers
    p = d.people()
    if not p.empty:
        p = p.assign(n=p["name"].map(norm_name)).sort_values("first_year")
        for n, g in p[p["n"] != ""].groupby("n"):
            if len(g) < 2 or len(g) > 3:  # 4+ same-name people is a common name, not a split career
                continue
            rows = g.to_dict("records")
            for a, b in itertools.pairwise(rows):
                if b["first_year"] in (a["last_year"] + 1, a["last_year"] + 2) and \
                        (b["last_year"] - a["first_year"]) <= 5:
                    out.append(issue("person", b["person_id"], b["name"], "duplicate_person", "warn", a["person_id"],
                                     other_person_id=a["person_id"], other_years=f"{a['first_year']}-{a['last_year']}",
                                     other_team=a["first_team"], years=f"{b['first_year']}-{b['last_year']}",
                                     team=b["first_team"], why="same name, consecutive careers under two Synergy ids"))
    r = d.recruits
    if not r.empty:
        # (b) two recruits linked to the same person
        linked = r.dropna(subset=["person_id"])
        for pid, g in linked.groupby("person_id"):
            if len(g) > 1:
                out.append(issue("person", pid, g["name"].iloc[0], "duplicate_recruit_link", "error",
                                 recruits=[f"{x.name} ({x.class_year}, #{x.rank})" for x in g.itertuples()]))
        # (c) same name + same high school in two classes (reclassification duplicate)
        rr = r.assign(n=r["name"].map(norm_name), hs=r["high_school"].fillna("").str.lower().str.strip())
        for (n, hs), g in rr[rr["hs"] != ""].groupby(["n", "hs"]):
            if g["class_year"].nunique() > 1:
                for x in g.iloc[1:].itertuples():
                    out.append(issue("recruit", x.espn_recruit_id, x.name, "duplicate_recruit", "warn",
                                     classes=sorted(int(c) for c in g["class_year"]), high_school=x.high_school))
    return out


def check_unlinked_recruits(d: QAData, max_rank: int = 100) -> list[dict]:
    r = d.recruits
    if r.empty or d.seasons.empty:
        return []
    last = int(d.seasons["season_year"].max())
    # class C plays its first season in spring C+1
    u = r[r["person_id"].isna() & (r["class_year"] + 1 <= last) & (r["rank"] <= max_rank)]
    return [issue("recruit", x.espn_recruit_id, x.name, "unlinked_recruit", "error" if x.rank <= 25 else "warn",
                  class_year=int(x.class_year), rank=int(x.rank), committed_school=_str(x.committed_school),
                  why="ranked recruit with no Synergy college record (not in D1, redshirt, or a missed match)")
            for x in u.itertuples()]


def _officials(d: QAData) -> pd.DataFrame | None:
    """Official rosters (WS-C) mapped to person_id. None if the table isn't there or can't be linked."""
    o = d.official_rosters
    if o is None or o.empty:
        return None
    o = o.copy()
    for c in ("person_id", "synergy_player_id", "player_id", "career_id"):
        if c in o and o[c].notna().any():
            o["person_id"] = o[c]
            return o.dropna(subset=["person_id"])
    if {"name", "season_year"} <= set(o.columns) and not d.seasons.empty:
        s = d.seasons[["person_id", "season_year", "name"]].assign(n=lambda x: x["name"].map(norm_name))
        o["n"] = o["name"].map(norm_name)
        m = o.merge(s.drop(columns="name"), on=["n", "season_year"])
        m = m[m.groupby(["n", "season_year"])["person_id"].transform("nunique") == 1]
        return m
    return None


def check_height_conflicts(d: QAData, tol: int = 3) -> list[dict]:
    out = []
    pe = person_espn_map(d)
    ea = d.espn_athletes[["espn_athlete_id", "height_in"]].rename(columns={"height_in": "espn_h"}) \
        if not d.espn_athletes.empty else pd.DataFrame(columns=["espn_athlete_id", "espn_h"])
    ea = ea.assign(espn_athlete_id=ea["espn_athlete_id"].astype(str))
    syn_h = (d.seasons.dropna(subset=["height_in"]).sort_values("season_year").groupby("person_id")["height_in"].last()
             if not d.seasons.empty and "height_in" in d.seasons else pd.Series(dtype=float))
    off = _officials(d)
    off_h = (off.dropna(subset=["height_in"]).sort_values("season_year").groupby("person_id")["height_in"].last()
             if off is not None and "height_in" in off and "season_year" in off else pd.Series(dtype=float))

    # every person with a recruit row or an ESPN athlete row
    base = d.recruits.dropna(subset=["person_id"])[["person_id", "name", "height_in", "espn_recruit_id"]] \
        .rename(columns={"height_in": "recruit_h"}).drop_duplicates("person_id") if not d.recruits.empty else \
        pd.DataFrame(columns=["person_id", "name", "recruit_h", "espn_recruit_id"])
    people = d.people()[["person_id", "name"]]
    base = people.merge(base.drop(columns="name"), on="person_id", how="left")
    base = base.merge(pe[["person_id", "espn_athlete_id"]], on="person_id", how="left").merge(ea, on="espn_athlete_id", how="left")
    base["synergy_h"] = base["person_id"].map(syn_h)
    base["official_h"] = base["person_id"].map(off_h)
    srcs = ["recruit_h", "espn_h", "synergy_h", "official_h"]
    for x in base.itertuples():
        vals = {s: getattr(x, s) for s in srcs if pd.notna(getattr(x, s)) and HEIGHT_RANGE[0] <= getattr(x, s) <= HEIGHT_RANGE[1]}
        if len(vals) < 2:
            continue
        spread = max(vals.values()) - min(vals.values())
        if spread >= tol:
            out.append(issue("person", x.person_id, x.name, "height_conflict", "error" if spread >= 5 else "warn",
                             **{k.replace("_h", ""): int(v) for k, v in vals.items()}, spread_in=int(spread)))
    return out


# national prep schools: ESPN's recruit hometown is often the school's town, not where she grew up
PREP = re.compile(r"academy|prep|montverde|\bimg\b|sunrise|la lumiere|link|christian|bishop|saint|\bst\.? ", re.IGNORECASE)


def _state_of(hometown) -> str | None:
    m = re.search(r",\s*([A-Z]{2})\s*$", hometown or "")
    return m.group(1) if m else None


def check_hometown_conflicts(d: QAData) -> list[dict]:
    """ESPN recruit hometown vs ESPN college athlete hometown (vs official roster hometown when present).
    Different states → warn; same state, different city → info (often HS town vs birthplace)."""
    if d.recruits.empty or d.espn_athletes.empty:
        return []
    pe = person_espn_map(d)
    r = d.recruits.dropna(subset=["person_id"]).merge(pe[["person_id", "espn_athlete_id"]].rename(
        columns={"espn_athlete_id": "eid"}), on="person_id", how="left")
    r["eid"] = r["eid"].fillna(r.get("espn_athlete_id")).astype(str)
    ea = d.espn_athletes.assign(espn_athlete_id=d.espn_athletes["espn_athlete_id"].astype(str)).set_index("espn_athlete_id")
    off = _officials(d)
    off_town = None
    if off is not None and "hometown" in off:
        off_town = off.dropna(subset=["hometown"]).sort_values("season_year" if "season_year" in off else "person_id") \
            .groupby("person_id")["hometown"].last()
    out = []
    for x in r.itertuples():
        rec_city = (x.hometown or "").rsplit(",", 1)[0].strip().lower() if isinstance(x.hometown, str) else ""
        rec_state = x.state if isinstance(x.state, str) else _state_of(x.hometown)
        srcs = {}
        if x.eid in ea.index:
            a = ea.loc[x.eid]
            if isinstance(a.get("state"), str) and (a.get("country") in (None, "USA") or pd.isna(a.get("country"))):
                srcs["espn_athlete"] = (str(a.get("city") or "").lower(), a["state"])
        if off_town is not None and x.person_id in off_town.index:
            t = off_town[x.person_id]
            srcs["official_roster"] = (t.rsplit(",", 1)[0].strip().lower(), _state_of(t) or "")
        for src, (city, st) in srcs.items():
            if not rec_state or not st:
                continue
            if st != rec_state:
                prep = bool(PREP.search(str(x.high_school or "")))
                out.append(issue("person", x.person_id, x.name, "hometown_conflict", "info" if prep else "warn", src,
                                 prep_school=prep,
                                 recruit=x.hometown, other_source=src, other=f"{city.title()}, {st}"))
            elif city and rec_city and fuzz.ratio(city, rec_city) < 80:
                out.append(issue("person", x.person_id, x.name, "hometown_conflict", "info", src,
                                 recruit=x.hometown, other_source=src, other=f"{city.title()}, {st}"))
    return out


def _hs_key(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"\([a-z]{2}\)", " ", s)
    s = re.sub(r"\b(high school|high|school|hs|academy|prep|preparatory|the|of|and|catholic)\b", " ", s)
    return re.sub(r"[^a-z ]", " ", re.sub(r"\s+", " ", s)).strip()


def check_high_school_conflicts(d: QAData) -> list[dict]:
    """ESPN recruit high school vs Synergy "High School Girls" career teams (and official rosters)."""
    if d.recruits.empty:
        return []
    out = []
    hs = d.career[d.career["league_abbr"] == "HSG"] if not d.career.empty else pd.DataFrame()
    if not hs.empty:  # the HSG league also holds all-star / showcase teams ("Team West"); real schools end in "(ST)"
        hs = hs[hs["team_name"].str.contains(r"\([A-Z]{2}\)\s*$", na=False)]
    hs_by = hs.groupby("person_id")["team_name"].apply(list) if not hs.empty else pd.Series(dtype=object)
    off = _officials(d)
    off_hs = off.dropna(subset=["high_school"]).groupby("person_id")["high_school"].last() \
        if off is not None and "high_school" in off else pd.Series(dtype=object)
    for x in d.recruits.dropna(subset=["person_id", "high_school"]).itertuples():
        mine = _hs_key(x.high_school)
        if not mine:
            continue
        others = {}
        if x.person_id in hs_by.index:
            others["synergy_hs"] = hs_by[x.person_id]
        if x.person_id in off_hs.index:
            others["official_roster"] = [off_hs[x.person_id]]
        for src, teams in others.items():
            best = max(fuzz.token_set_ratio(mine, _hs_key(t)) for t in teams)
            if best < 60:
                out.append(issue("person", x.person_id, x.name, "high_school_conflict", "warn" if src == "official_roster" else "info",
                                 src, recruit=x.high_school, other_source=src, other=teams[:3], similarity=best))
    return out


def check_class_years(d: QAData) -> list[dict]:
    out = []
    p = d.people().set_index("person_id") if not d.seasons.empty else pd.DataFrame()
    for x in d.recruits.dropna(subset=["person_id"]).itertuples():
        if x.person_id not in p.index:
            continue
        first = int(p.at[x.person_id, "first_year"])
        gap = first - (int(x.class_year) + 1)
        if gap <= -2:
            out.append(issue("person", x.person_id, x.name, "class_year_mismatch", "error", "early",
                             class_year=int(x.class_year), first_d1_season=first,
                             why="college seasons 2+ years before HS graduation — wrong link or wrong class"))
        elif gap == -1:  # e.g. Cassandre Prosper / Chloe Kitts enrolled in January of their senior year
            out.append(issue("person", x.person_id, x.name, "class_year_mismatch", "info", "early",
                             class_year=int(x.class_year), first_d1_season=first,
                             why="played the season ending in her HS class year: mid-year enrollee, reclass, or a wrong link"))
        elif gap >= 2:
            out.append(issue("person", x.person_id, x.name, "class_year_mismatch", "warn" if gap >= 3 else "info", "late",
                             class_year=int(x.class_year), first_d1_season=first,
                             why="first D1 season 2+ years after HS class (redshirt/injury/JUCO, or a wrong link)"))
    # her age group on a circuit vs her ESPN class: 17U in summer 2025 is the class of 2026 at the earliest
    m = d.pathways
    if not m.empty and not d.recruits.empty:
        cls = d.recruits.dropna(subset=["person_id"]).drop_duplicates("person_id").set_index("person_id")["class_year"]
        mm = m.dropna(subset=["person_id", "est_class_year"]).copy()
        mm["recruit_class_year"] = mm["person_id"].map(cls)
        mm = mm.dropna(subset=["recruit_class_year"])
        # an age group is an upper bound on age: top recruits play up a year or two, nobody plays down
        gap = mm["est_class_year"] - mm["recruit_class_year"]
        mm = mm[(gap >= 2) | (gap <= -4)]
        for x in mm.itertuples():
            out.append(issue("circuit_player", f"{x.league_abbr}:{x.player_id}", x.name, "class_year_mismatch", "warn",
                             f"circuit{x.season_year}", circuit=f"{x.league_name} {x.season_year} {x.division or ''}".strip(),
                             implied_class=int(x.est_class_year), recruit_class=int(x.recruit_class_year),
                             person_id=x.person_id))
    return out


def check_impossible_values(d: QAData) -> list[dict]:
    out = []
    r = d.recruits
    if not r.empty:
        bad = r[r["height_in"].notna() & ~r["height_in"].between(*HEIGHT_RANGE)]
        out += [issue("recruit", x.espn_recruit_id, x.name, "impossible_value", "error", "height",
                      field="height_in", value=x.height_in) for x in bad.itertuples()]
        if "grade" in r:
            bad = r[r["grade"].notna() & ~r["grade"].between(0, 100)]
            out += [issue("recruit", x.espn_recruit_id, x.name, "impossible_value", "error", "grade",
                          field="grade", value=x.grade) for x in bad.itertuples()]
    ea = d.espn_athletes
    if not ea.empty:
        bad = ea[ea["height_in"].notna() & ~ea["height_in"].between(*HEIGHT_RANGE)]
        pe = person_espn_map(d)
        pid = dict(zip(pe["espn_athlete_id"], pe["person_id"]))
        out += [issue("person" if str(x.espn_athlete_id) in pid else "espn_athlete", pid.get(str(x.espn_athlete_id), x.espn_athlete_id),
                      x.name, "impossible_value", "warn", "espn_height", field="espn_athletes.height_in", value=x.height_in)
                for x in bad.itertuples()]
    s = d.seasons
    if not s.empty:
        g = s["games"].fillna(0)
        mpg = s["minutes"] / g.where(g > 0)
        bad = s[(g > 45) | (mpg > 45) | (s["points"].fillna(0) < 0) | (s["minutes"].fillna(0) < 0)]
        out += [issue("person", x.person_id, x.name, "impossible_value", "error", f"season{x.season_year}",
                      field="syn_player_seasons", season_year=int(x.season_year), games=x.games, minutes=x.minutes,
                      points=x.points) for x in bad.itertuples()]
        if "height_in" in s:
            bad = s[s["height_in"].notna() & ~s["height_in"].between(*HEIGHT_RANGE)].drop_duplicates("person_id")
            out += [issue("person", x.person_id, x.name, "impossible_value", "warn", "synergy_height",
                          field="syn_player_seasons.height_in", value=x.height_in) for x in bad.itertuples()]
    c = d.pathways
    if not c.empty:
        gp = c["games"].fillna(0)
        ppg, rpg = c["points"].fillna(0) / gp.where(gp > 0), c["rebounds"].fillna(0) / gp.where(gp > 0)
        bad = c[(ppg > 45) | (c["points"].fillna(0) < 0) | (gp <= 0) | (gp > 80) | (rpg > 30)
                | (c["fgm"].fillna(0) > c["fga"].fillna(0)) | (c["fg3m"].fillna(0) > c["fg3a"].fillna(0))
                | (c["ftm"].fillna(0) > c["fta"].fillna(0))]
        out += [issue("circuit_player", f"{x.league_abbr}:{x.player_id}", x.name, "impossible_value", "warn",
                      f"{x.season_year}{x.team_name}", source=x.league_name, season=int(x.season_year), team=x.team_name,
                      gp=x.games, points=x.points, rebounds=x.rebounds, fg=f"{x.fgm}/{x.fga}", fg3=f"{x.fg3m}/{x.fg3a}",
                      ft=f"{x.ftm}/{x.fta}")
                for x in bad.itertuples()]
    return out


def check_aau_conflicts(d: QAData) -> list[dict]:
    """AAU attribution: ESPN recruit AAU vs the circuit teams in her Synergy career."""
    from app.circuits import same_program

    out = []
    car = d.career[d.career["league_abbr"].isin(["AdG", "UAG", "NGL"])] if not d.career.empty else pd.DataFrame()
    names = d.people().set_index("person_id")["name"] if not d.seasons.empty else pd.Series(dtype=str)
    if not car.empty:
        # two shoe circuits in the same summer
        multi = car.groupby(["person_id", "season_year"])["league_abbr"].nunique()
        for pid, yr in multi[multi > 1].index:
            teams = car[(car["person_id"] == pid) & (car["season_year"] == yr)]
            out.append(issue("person", pid, names.get(pid), "aau_conflict", "info", f"multi{yr}",
                             season=int(yr), synergy=[f"{a}: {t}" for a, t in zip(teams["league_abbr"], teams["team_name"])],
                             why="on two shoe circuits in one summer (club switch, guest player, or a mis-stitched career)"))
    r = d.recruits
    if not r.empty and "aau_program" in r and r["aau_program"].notna().any() and not car.empty:
        last = car.sort_values("season_year").drop_duplicates("person_id", keep="last").set_index("person_id")["team_name"]
        for x in r.dropna(subset=["person_id", "aau_program"]).itertuples():
            if x.person_id in last.index and not same_program(x.aau_program, last[x.person_id]):
                out.append(issue("person", x.person_id, x.name, "aau_conflict", "warn", "espn",
                                 espn=x.aau_program, synergy=last[x.person_id]))
    return out


def _espn_to_synergy_teams(d: QAData, min_players: int = 3) -> dict[str, str]:
    """ESPN team name -> the Synergy team name most same-name same-season players share with it
    ("Detroit Mercy" -> "Detroit Titans", "UTEP" -> "UTEP Miners")."""
    s = d.seasons[["season_year", "name", "team_name"]].assign(n=lambda x: x["name"].map(norm_name))
    e = d.espn_seasons[["season_year", "name", "team_name"]].assign(n=lambda x: x["name"].map(norm_name))
    m = s.merge(e, on=["season_year", "n"], suffixes=("", "_espn"))
    if m.empty:
        return {}
    k = m.groupby(["team_name_espn", "team_name"]).size().reset_index(name="k").sort_values("k", ascending=False)
    k = k[k["k"] >= min_players].drop_duplicates("team_name_espn")
    return dict(zip(k["team_name_espn"], k["team_name"]))


def check_team_mismatch(d: QAData) -> list[dict]:
    """Same person, same season: Synergy team vs ESPN (wehoop) team. Uses only exact ESPN links (recruit
    `espn_athlete_id`), so a mismatch points at a wrong Synergy link or a mis-stitched career."""
    out = []
    r = d.recruits
    if r.empty or d.seasons.empty or d.espn_seasons.empty or "espn_athlete_id" not in r:
        return out
    link = r.dropna(subset=["person_id", "espn_athlete_id"])[["person_id", "espn_athlete_id", "name"]]
    link = link.assign(espn_athlete_id=link["espn_athlete_id"].astype(str))
    es = d.espn_seasons.assign(espn_athlete_id=d.espn_seasons["espn_athlete_id"].astype(str))
    s = d.seasons[["person_id", "season_year", "team_name"]]
    j = link.merge(s, on="person_id").merge(es[["espn_athlete_id", "season_year", "team_name"]],
                                           on=["espn_athlete_id", "season_year"], suffixes=("", "_espn"))
    tmap = _espn_to_synergy_teams(d)
    for x in j.itertuples():
        mapped = tmap.get(x.team_name_espn)
        if mapped is not None:
            if mapped == x.team_name:
                continue
        else:
            a, b = norm_school(x.team_name), norm_school(x.team_name_espn)
            raw = (str(x.team_name).lower(), str(x.team_name_espn).lower())
            if same_school(a, b) or same_school(b, a) or fuzz.token_set_ratio(a, b) >= 80 or fuzz.partial_ratio(*raw) >= 95:
                continue
        out.append(issue("person", x.person_id, x.name, "synergy_espn_team_mismatch", "warn", str(x.season_year),
                         season_year=int(x.season_year), synergy=x.team_name, espn=x.team_name_espn))
    return out


def check_missing_origins(d: QAData, min_minutes: float = 300, since: int = 2020) -> list[dict]:
    """Rotation players (≥300 min in a season since 2020) with no hometown from any source."""
    if d.seasons.empty:
        return []
    s = d.seasons
    who = s[(s["season_year"] >= since) & (s["minutes"].fillna(0) >= min_minutes)]["person_id"].unique()
    have = set(d.recruits.dropna(subset=["person_id", "hometown"])["person_id"]) if not d.recruits.empty else set()
    pe = person_espn_map(d)
    if not d.espn_athletes.empty:
        ea = d.espn_athletes[d.espn_athletes["state"].notna() | d.espn_athletes["country"].notna()]
        have |= set(pe[pe["espn_athlete_id"].isin(ea["espn_athlete_id"].astype(str))]["person_id"])
    off = _officials(d)
    if off is not None and "hometown" in off:
        have |= set(off.dropna(subset=["hometown"])["person_id"])
    p = d.people().set_index("person_id")
    return [issue("person", pid, p.at[pid, "name"] if pid in p.index else None, "missing_origin", "info",
                  last_team=None if pid not in p.index else p.at[pid, "first_team"],
                  why="no hometown from ESPN recruit, ESPN athlete or official roster")
            for pid in who if pid not in have]


def check_stale_ingests(d: QAData) -> list[dict]:
    out = []
    for key, (warn, err) in FRESHNESS.items():
        v = d.meta.get(key)
        if not v:
            out.append(issue("dataset", key, key.replace("_last_ingest", ""), "stale_ingest", "warn",
                             why="never ingested"))
            continue
        ts = pd.Timestamp(v)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
        age = (d.now - ts).days
        if age > warn:
            out.append(issue("dataset", key, key.replace("_last_ingest", ""), "stale_ingest",
                             "error" if age > err else "warn", last_ingest=v, age_days=age, warn_after_days=warn))
    return out


def check_circuit_identity(d: QAData) -> list[dict]:
    """A circuit line Synergy files under a D1 person with a clearly different name: its career stitching is wrong."""
    m = d.pathways
    if m.empty or "person_name" not in m:
        return []
    out = []
    for x in m.dropna(subset=["person_id", "person_name"]).drop_duplicates(["person_id", "player_id"]).itertuples():
        a, b = norm_name(x.name), norm_name(x.person_name)
        if a and b and fuzz.token_set_ratio(a, b) < 70 and a.split()[-1] != b.split()[-1]:
            out.append(issue("person", x.person_id, x.person_name, "circuit_identity_conflict", "warn",
                             f"{x.league_abbr}{x.season_year}{x.player_id}", circuit_name=x.name, circuit_team=x.team_name,
                             season=int(x.season_year), why="a Synergy circuit line in her career belongs to a differently named player"))
    return out


STAFF_FIX_HINT = ("Override this team-season: field hc (value: name), add or title (value: 'Name|AC'), or "
                  "remove (value: name). One override per person; several can coexist. Then run `wbb coaches build`.")


def check_coach_staffs(d: QAData) -> list[dict]:
    """Coaching staffs (resolved): low-confidence team-seasons, team-seasons with an official roster but
    no staff, two head coaches listed, or one coach (coach_id) on two schools' staffs in one season."""
    st, ro, ss = d.staff_resolved, d.official_rosters, d.staff_seasons
    if st is None or st.empty:
        return []
    out = []
    if ss is not None and not ss.empty:
        for r in ss[(ss["confidence"] < 60) & (ss["n_staff"] > 0)].itertuples():
            out.append(issue("team_season", f"{r.team_id}:{r.season_year}", r.hc_name, "coach_staff",
                             "warn" if r.confidence < 40 else "info", key="low_confidence",
                             team_id=r.team_id, season_year=int(r.season_year), confidence=int(r.confidence),
                             why=r.flags, fix=STAFF_FIX_HINT))
    have = set(zip(st["team_id"], st["season_year"]))
    if ro is not None and not ro.empty:
        for team, yr in sorted(set(zip(ro["team_id"], ro["season_year"])) - have):
            out.append(issue("team_season", f"{team}:{yr}", None, "coach_staff", "info", key="no_staff",
                             team_id=team, season_year=int(yr), why="official roster has no coaching staff",
                             fix=STAFF_FIX_HINT))
    hc = st[st["title_norm"] == "HC"].groupby(["team_id", "season_year"])["name"].agg(list)
    for (team, yr), names in hc.items():
        if len(names) > 1:
            out.append(issue("team_season", f"{team}:{yr}", None, "coach_staff", "warn", key="two_hc",
                             team_id=team, season_year=int(yr), head_coaches=names,
                             why="more than one head coach listed (co-head coaches or a mis-normalized title)",
                             fix=STAFF_FIX_HINT))
    dup = st.dropna(subset=["coach_id"]).groupby(["coach_id", "season_year"])["team_id"].agg(lambda x: sorted(set(x)))
    for (cid, yr), teams in dup.items():
        if len(teams) > 1:
            out.append(issue("coach", cid, cid, "coach_staff", "warn", key=f"two_teams:{yr}",
                             season_year=int(yr), teams=teams, why="same coach on two staffs in one season"))
    return out


CHECKS = {
    "duplicate_people": check_duplicate_people,
    "unlinked_recruits": check_unlinked_recruits,
    "height_conflicts": check_height_conflicts,
    "hometown_conflicts": check_hometown_conflicts,
    "high_school_conflicts": check_high_school_conflicts,
    "class_years": check_class_years,
    "impossible_values": check_impossible_values,
    "aau_conflicts": check_aau_conflicts,
    "team_mismatch": check_team_mismatch,
    "missing_origins": check_missing_origins,
    "stale_ingests": check_stale_ingests,
    "circuit_identity": check_circuit_identity,
    "coach_staffs": check_coach_staffs,
}


# ---- confidence ----------------------------------------------------------------

def confidence(d: QAData, issues: pd.DataFrame) -> pd.DataFrame:
    """Per person (and per unlinked recruit): 0-100. Base 60, + evidence that independent sources agree,
    − penalties for open/accepted issues (ignored issues don't count)."""
    p = d.people()
    live = issues[issues["status"] != "ignored"] if "status" in issues else issues
    sev = live.groupby(["entity_type", "entity_id"])["severity"].value_counts().unstack(fill_value=0) \
        if not live.empty else pd.DataFrame()
    pe = person_espn_map(d)
    rec_ids = set(d.recruits["person_id"].dropna()) if not d.recruits.empty else set()
    espn_ids = set(pe["person_id"])
    circ_ids = set(d.pathways["person_id"].dropna()) if not d.pathways.empty else set()
    aau_ids = set(d.career[d.career["league_abbr"].isin(["AdG", "UAG", "NGL"])]["person_id"]) if not d.career.empty else set()

    def counts(et, eid):
        if sev.empty or (et, eid) not in sev.index:
            return 0, 0, 0
        row = sev.loc[(et, eid)]
        return int(row.get("error", 0)), int(row.get("warn", 0)), int(row.get("info", 0))

    rows = []
    for x in p.itertuples():
        f = {"base": 60}
        if x.person_id in rec_ids:
            f["espn_recruit_link"] = 15
        if x.person_id in espn_ids:
            f["espn_athlete_link"] = 10
        if x.person_id in circ_ids:
            f["circuit_match"] = 10
        if x.person_id in aau_ids:
            f["synergy_aau"] = 5
        e, w, i = counts("person", x.person_id)
        if e or w or i:  # info issues are capped at 3 so a missing hometown alone can't sink a player
            f["issues"] = -(e * PENALTY["error"] + w * PENALTY["warn"] + min(i, 3) * PENALTY["info"])
        rows.append({"entity_type": "person", "entity_id": x.person_id, "name": x.name,
                     "score": float(np.clip(sum(f.values()), 0, 100)), "n_error": e, "n_warn": w, "n_info": i,
                     "factors": json.dumps(f)})
    if not d.recruits.empty:
        for x in d.recruits[d.recruits["person_id"].isna()].itertuples():
            f = {"base": 60}
            e, w, i = counts("recruit", x.espn_recruit_id)
            if e or w or i:
                f["issues"] = -(e * PENALTY["error"] + w * PENALTY["warn"] + min(i, 3) * PENALTY["info"])
            rows.append({"entity_type": "recruit", "entity_id": str(x.espn_recruit_id), "name": x.name,
                         "score": float(np.clip(sum(f.values()), 0, 100)), "n_error": e, "n_warn": w, "n_info": i,
                         "factors": json.dumps(f)})
    return pd.DataFrame(rows)


def confidence_band(score: float | None) -> str:
    if score is None or (isinstance(score, float) and np.isnan(score)):
        return "unknown"
    return "high" if score >= 80 else "medium" if score >= 55 else "low"


# ---- loading / running ---------------------------------------------------------

def _table_exists(name: str) -> bool:
    return bool(len(query_df("SELECT 1 FROM information_schema.tables WHERE table_name = ?", [name])))


def load() -> QAData:
    pid = "coalesce(m.career_id, {c})"
    seasons = query_df(f"""
        SELECT {pid.format(c='s.player_id')} AS person_id, s.season_year,
               regexp_replace(trim(s.name), '\\s+', ' ', 'g') AS name, s.team_name, s.games, s.minutes,
               s.points, s.height_in
        FROM syn_player_seasons s LEFT JOIN syn_player_map m USING (player_id)
        WHERE s.player_id NOT LIKE 'demo-%'""")
    # one row per person-season: the team where she played most
    seasons = seasons.sort_values("minutes", ascending=False).drop_duplicates(["person_id", "season_year"])
    recruits = query_df(f"""
        SELECT r.*, {pid.format(c='r.synergy_player_id')} AS person_id
        FROM recruits r LEFT JOIN syn_player_map m ON m.player_id = r.synergy_player_id
        WHERE r.source = 'espn'""")
    recruits.loc[recruits["synergy_player_id"].isna(), "person_id"] = None
    career = query_df("""SELECT career_id AS person_id, player_id, league_abbr, season_year, team_name
                         FROM syn_career_items""")
    off = None
    if _table_exists("official_rosters"):
        off = query_df("SELECT * FROM official_rosters")
        if "season" in off and "season_year" not in off:
            off = off.rename(columns={"season": "season_year"})
    return QAData(
        recruits=apply_overrides(recruits, "recruit"),
        seasons=seasons,
        espn_athletes=query_df("SELECT * FROM espn_athletes"),
        espn_seasons=query_df("SELECT espn_athlete_id, season_year, name, team_name FROM espn_athlete_seasons"),
        career=career,
        pathways=load_pathways(),
        official_rosters=off,
        staff_resolved=query_df("SELECT * FROM staff_resolved") if _table_exists("staff_resolved") else None,
        staff_seasons=query_df("SELECT * FROM staff_seasons") if _table_exists("staff_seasons") else None,
        meta=dict(query_df("SELECT key, value FROM meta").values.tolist()),
    )


def load_pathways() -> pd.DataFrame:
    """Grassroots-circuit lines with the D1 person they belong to (None for players not in college yet)."""
    from app.pathways import class_year

    if not _table_exists("syn_path_box"):
        return pd.DataFrame()
    df = query_df("""
        SELECT pp.d1_player_id AS person_id, b.player_id, b.name, b.league_abbr, b.league_name, b.season_year, b.division,
               b.team_name, b.games, b.points, b.off_reb + b.def_reb AS rebounds, b.fgm, b.fga, b.fg3m, b.fg3a, b.ftm, b.fta
        FROM syn_path_box b
        LEFT JOIN (SELECT player_id, min(career_id) AS career_id FROM syn_path_careers GROUP BY 1) k USING (player_id)
        LEFT JOIN path_players pp ON pp.person_id = coalesce(k.career_id, b.player_id)
        WHERE b.level = 'grassroots'""")
    if df.empty:
        return df
    names = query_df("""SELECT coalesce(m.career_id, s.player_id) AS person_id, arg_max(s.name, s.season_year) AS person_name
                        FROM syn_player_seasons s LEFT JOIN syn_player_map m USING (player_id) GROUP BY 1""")
    df = df.merge(names, on="person_id", how="left")
    df["est_class_year"] = [class_year(y, dv, t) for y, dv, t in zip(df["season_year"], df["division"], df["team_name"])]
    return df


def find_issues(d: QAData, only: list[str] | None = None) -> pd.DataFrame:
    found = []
    for name, fn in CHECKS.items():
        if only and name not in only:
            continue
        found += fn(d)
    df = pd.DataFrame(found, columns=["issue_id", "entity_type", "entity_id", "entity_name", "check_name", "severity", "details"])
    return df.drop_duplicates("issue_id")


def run_checks(d: QAData | None = None) -> dict:
    d = d or load()
    found = find_issues(d)
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    prev = query_df("SELECT issue_id, status, note, first_seen, updated_at, updated_by FROM qa_issues")
    df = found.merge(prev, on="issue_id", how="left")
    df["status"] = df["status"].fillna("open")
    df["first_seen"] = pd.to_datetime(df["first_seen"]).fillna(now)
    df["last_seen"] = now
    df["details"] = df["details"].map(json.dumps)
    # triaged issues that no longer fire are kept (with their old last_seen) as an audit trail;
    # untriaged ones that disappeared are dropped
    with connect() as con:
        con.execute("DELETE FROM qa_issues WHERE status = 'open'")
        if len(df):
            con.execute("DELETE FROM qa_issues WHERE issue_id IN (SELECT unnest(?))", [list(df["issue_id"])])
            upsert_df(con, "qa_issues", df[["issue_id", "entity_type", "entity_id", "entity_name", "check_name", "severity",
                                            "details", "status", "note", "first_seen", "last_seen", "updated_at", "updated_by"]])
        conf = confidence(d, df)
        con.execute("DELETE FROM qa_confidence")
        upsert_df(con, "qa_confidence", conf)
        set_meta(con, "qa_last_run", pd.Timestamp.now(tz="UTC").isoformat())
    by = df.groupby(["check_name", "severity"]).size()
    by_check: dict[str, dict] = {}
    for (c, s), n in by.items():
        by_check.setdefault(c, {})[s] = int(n)
    return {"issues": len(df), "by_check": by_check,
            "by_status": df["status"].value_counts().to_dict(),
            "confidence": conf["score"].describe().round(1).to_dict() if len(conf) else {}}


# ---- triage / overrides ----------------------------------------------------------

def list_issues(check: str | None = None, severity: str | None = None, status: str | None = "open",
                entity_type: str | None = None, entity_id: str | None = None, q: str | None = None,
                limit: int = 500, offset: int = 0) -> list[dict]:
    where, params = ["1=1"], []
    for col, v in (("check_name", check), ("severity", severity), ("status", status), ("entity_type", entity_type),
                   ("entity_id", entity_id)):
        if v:
            where.append(f"{col} = ?")
            params.append(v)
    if q:
        where.append("(entity_name ILIKE ? OR entity_id ILIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    df = query_df(f"""SELECT * FROM qa_issues WHERE {' AND '.join(where)}
                      ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, check_name, entity_name
                      LIMIT {int(limit)} OFFSET {int(offset)}""", params)
    df["details"] = df["details"].map(lambda s: json.loads(s) if isinstance(s, str) else s)
    return df.to_dict("records")


def set_status(issue_id: str, status: str, note: str | None = None, author: str | None = None) -> dict:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    with connect() as con:
        n = con.execute("SELECT count(*) FROM qa_issues WHERE issue_id = ?", [issue_id]).fetchone()[0]
        if not n:
            raise KeyError(issue_id)
        con.execute("UPDATE qa_issues SET status = ?, note = coalesce(?, note), updated_at = now(), updated_by = ? WHERE issue_id = ?",
                    [status, note, author, issue_id])
    return {"issue_id": issue_id, "status": status}


STAFF_ENTITY_TYPES = ("staff", "team_season")  # team_season = what coach_staff issues are filed as
TITLE_CODES = ("HC", "AHC", "AC", "DBO", "DPD", "Video", "GA", "Strength", "Trainer", "Other")


def add_override(entity_type: str, entity_id: str, field: str, value, reason: str = "", author: str | None = None,
                 issue_id: str | None = None) -> dict:
    """Record a manual correction. Staff corrections (entity_type staff / team_season) go to
    staff_overrides, keyed by person; everything else to the generic overrides table."""
    if entity_type in STAFF_ENTITY_TYPES:
        return add_staff_override(entity_id, field, value, reason, author, issue_id)
    oid = hashlib.sha1(f"{entity_type}|{entity_id}|{field}".encode()).hexdigest()[:16]
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO overrides VALUES (?, ?, ?, ?, ?, ?, ?, ?, now())",
                    [oid, entity_type, str(entity_id), field, None if value is None else str(value), reason, author, issue_id])
        _accept_issue(con, issue_id, f"override {field}={value}: {reason}", author)
    return {"override_id": oid}


def parse_staff_override(entity_id: str, field: str, value) -> dict:
    """'<team_id>:<season_year>' + field hc/add/title/remove + value 'Name' or 'Name|TITLE' -> row fields.
    Raises ValueError with a message the UI can show."""
    from app.staff_integrity import OVERRIDE_ACTIONS

    try:
        team_id, yr = str(entity_id).rsplit(":", 1)
        season_year = int(yr)
    except ValueError:
        raise ValueError("entity_id must be '<team_id>:<season_year>'") from None
    action = (field or "").strip().lower()
    if action not in OVERRIDE_ACTIONS:
        raise ValueError(f"field must be one of {', '.join(OVERRIDE_ACTIONS)}")
    name, _, title = str(value or "").partition("|")
    name, title = name.strip(), title.strip() or None
    if not name:
        raise ValueError("value must name the person, e.g. 'Jane Doe' or 'Jane Doe|AC'")
    if action in ("add", "title"):
        title = title or "AC"
        if title not in TITLE_CODES:
            raise ValueError(f"title must be one of {', '.join(TITLE_CODES)}")
    return {"team_id": team_id, "season_year": season_year, "name": name, "action": action,
            "title_norm": "HC" if action == "hc" else title}


def add_staff_override(entity_id: str, field: str, value, reason: str = "", author: str | None = None,
                       issue_id: str | None = None) -> dict:
    o = parse_staff_override(entity_id, field, value)
    oid = hashlib.sha1(f"staff|{o['team_id']}|{o['season_year']}|{o['name']}".encode()).hexdigest()[:16]
    with connect() as con:
        con.execute("""INSERT OR REPLACE INTO staff_overrides VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, now())""",
                    [oid, o["team_id"], o["season_year"], o["name"], o["action"], o["title_norm"], reason, author, issue_id])
        _accept_issue(con, issue_id, f"staff {o['action']} {o['name']}: {reason}", author)
    return {"override_id": oid, "note": "applied on the next `wbb coaches build`"}


def _accept_issue(con, issue_id: str | None, note: str, author: str | None) -> None:
    if issue_id:
        con.execute("UPDATE qa_issues SET status = 'accepted', note = ?, updated_at = now(), updated_by = ? WHERE issue_id = ?",
                    [note.strip(), author, issue_id])


def delete_override(override_id: str) -> None:
    with connect() as con:
        con.execute("DELETE FROM overrides WHERE override_id = ?", [override_id])
        con.execute("DELETE FROM staff_overrides WHERE override_id = ?", [override_id])


def load_overrides(entity_type: str | None = None) -> pd.DataFrame:
    """Generic overrides, plus staff overrides shown in the same shape (entity_type 'staff',
    entity_id '<team>:<season>', field = action, value = 'Name|TITLE')."""
    if not _table_exists("overrides"):  # read-only connections don't run the schema
        return pd.DataFrame(columns=["override_id", "entity_type", "entity_id", "field", "value"])
    if entity_type and entity_type not in STAFF_ENTITY_TYPES:
        return query_df("SELECT * FROM overrides WHERE entity_type = ? ORDER BY created_at", [entity_type])
    staff = query_df("""SELECT override_id, 'staff' AS entity_type, team_id || ':' || season_year AS entity_id,
                               action AS field, name || coalesce('|' || title_norm, '') AS value, reason, author,
                               issue_id, created_at FROM staff_overrides""") if _table_exists("staff_overrides") else pd.DataFrame()
    if entity_type:
        return staff
    return pd.concat([query_df("SELECT * FROM overrides"), staff], ignore_index=True).sort_values("created_at", ascending=False)


def _cast(value, series: pd.Series):
    if value is None or str(value).lower() in ("", "null", "none"):
        return None
    if pd.api.types.is_bool_dtype(series):
        return str(value).lower() in ("1", "true", "yes")
    if pd.api.types.is_integer_dtype(series):
        return int(float(value))
    if pd.api.types.is_float_dtype(series):
        return float(value)
    return value


def apply_overrides(df: pd.DataFrame, entity_type: str, id_col: str | None = None,
                    overrides: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return `df` with manual overrides for `entity_type` applied (a copy; unmatched rows untouched).

    entity_type 'person' keys on `player_id` (career id), 'recruit' on `espn_recruit_id`,
    'circuit_player' on `player_key`; pass id_col to use another column. Fields that aren't columns of
    `df` are skipped, so one override table serves every view."""
    if df is None or df.empty:
        return df
    ov = load_overrides(entity_type) if overrides is None else overrides[overrides["entity_type"] == entity_type]
    if ov.empty:
        return df
    col = id_col or ID_COLUMNS.get(entity_type, "entity_id")
    if col not in df:
        return df
    out = df.copy()
    keys = out[col].astype(str)
    for o in ov.itertuples():
        if o.field not in out.columns:
            continue
        mask = keys == str(o.entity_id)
        if mask.any():
            v = _cast(o.value, out[o.field])
            if v is not None and pd.api.types.is_integer_dtype(out[o.field]) and out[o.field].dtype.kind == "i":
                out[o.field] = out[o.field].astype("Int64")
            if v is None and out[o.field].dtype.kind in "iub":
                out[o.field] = out[o.field].astype("object")
            out.loc[mask, o.field] = v
    return out


# ---- read models for API / tools ---------------------------------------------------

def summary() -> dict:
    meta = dict(query_df("SELECT key, value FROM meta").values.tolist())
    now = pd.Timestamp.now(tz="UTC")

    def age(v):
        if not v:
            return None
        t = pd.Timestamp(v)
        return (now - (t.tz_localize("UTC") if t.tzinfo is None else t)).days

    r = query_df("""SELECT class_year, count(*) n, count(synergy_player_id) linked,
                           count(*) FILTER (WHERE rank <= 100) top100,
                           count(synergy_player_id) FILTER (WHERE rank <= 100) top100_linked
                    FROM recruits WHERE source = 'espn' GROUP BY 1 ORDER BY 1""")
    last_season = query_df("SELECT max(season_year) y FROM syn_player_seasons")["y"].iloc[0]
    played = r[r["class_year"] + 1 <= (last_season or 0)]
    iss = query_df("SELECT check_name, severity, status, count(*) n FROM qa_issues GROUP BY ALL")
    conf = query_df("SELECT entity_type, score FROM qa_confidence")
    circ = pd.DataFrame()
    if _table_exists("syn_path_box"):
        from app.pathways import summary as pathways_summary

        circ = pathways_summary()
    gr = circ[circ["level"] == "grassroots"] if len(circ) else circ
    open_ = iss[iss["status"] == "open"]
    p = conf[conf["entity_type"] == "person"]["score"]
    return {
        "last_run": meta.get("qa_last_run"),
        "kpis": {
            "recruit_link_rate": round(100 * played["linked"].sum() / max(played["n"].sum(), 1), 1),
            "top100_link_rate": round(100 * played["top100_linked"].sum() / max(played["top100"].sum(), 1), 1),
            "circuit_rows": int(gr["players"].sum()) if len(gr) else 0,
            "circuit_match_rate": round(100 * gr["reached_d1"].sum() / max(gr["players"].sum(), 1), 1) if len(gr) else None,
            "open_errors": int(open_[open_["severity"] == "error"]["n"].sum()),
            "open_warnings": int(open_[open_["severity"] == "warn"]["n"].sum()),
            "open_info": int(open_[open_["severity"] == "info"]["n"].sum()),
            "triaged": int(iss[iss["status"] != "open"]["n"].sum()),
            "overrides": int(query_df("SELECT count(*) n FROM overrides")["n"].iloc[0]),
            "people_scored": len(p),
            "mean_confidence": round(float(p.mean()), 1) if len(p) else None,
            "low_confidence_people": int((p < 55).sum()),
        },
        "recruit_links": r.to_dict("records"),
        "issues_by_check": iss.to_dict("records"),
        "confidence_hist": (pd.cut(p, [0, 40, 55, 70, 80, 90, 100.1], right=False).value_counts().sort_index()
                            .rename_axis("band").reset_index(name="n").astype({"band": str}).to_dict("records")) if len(p) else [],
        "circuits": circ.to_dict("records"),
        "ingests": {k: {"value": v, "age_days": age(v)} for k, v in meta.items() if k.endswith("_last_ingest") or k == "qa_last_run"},
    }


def player_quality(person_id: str) -> dict:
    c = query_df("SELECT * FROM qa_confidence WHERE entity_type = 'person' AND entity_id = ?", [person_id])
    score = float(c["score"].iloc[0]) if len(c) else None
    return {
        "person_id": person_id,
        "confidence": score,
        "band": confidence_band(score),
        "factors": json.loads(c["factors"].iloc[0]) if len(c) else {},
        "issues": list_issues(entity_type="person", entity_id=person_id, status=None, limit=50),
        "overrides": load_overrides("person").query("entity_id == @person_id").to_dict("records")
        if not load_overrides("person").empty else [],
    }
