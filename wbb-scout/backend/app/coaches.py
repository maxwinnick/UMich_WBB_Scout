"""Coaches: identity across schools, tenures, the carousel (moves) and coaching trees.

`build()` reads the raw `official_staff` listings and `staff_overrides`, resolves them into the staff the
app shows (app.staff_integrity: overrides -> stale offseason edits dropped -> inference), assigns each
person a coach_id, and rewrites the derived tables: staff_resolved, staff_excluded, coaches,
coach_tenures, coach_moves, coach_tree_edges and staff_seasons. It never writes the raw table, so a
rebuild always gives the same result and deleting an override undoes it.

Identity: listings are grouped by a normalized name. A name on two schools' staffs in the same season
(after stale listings are dropped) is two people, split by school continuity and flagged `needs_review`.
`coach_alias` rows (manual identity fixes) always win.
"""

from __future__ import annotations

import itertools
import re
import unicodedata

import pandas as pd

from app.db import connect

RANK = {"HC": 9, "AHC": 8, "AC": 7, "DPD": 6, "DBO": 5, "Video": 4, "GA": 3, "Strength": 2, "Trainer": 1, "Other": 0}
COACHING = {"HC", "AHC", "AC"}  # on-court coaching titles
TREE_TITLES = {"AHC", "AC", "DPD", "DBO", "Video", "GA"}  # who "served under" a head coach
_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv)\b\.?", re.IGNORECASE)


def name_key(name: str) -> str:
    """Comparable form of a person's name: ASCII, lower case, no suffixes/honorifics/punctuation."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = _SUFFIX.sub("", s.lower())
    s = re.sub(r"\b(dr|coach)\b\.?", "", s)
    return re.sub(r"[^a-z]+", " ", s).strip()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def best_title(titles) -> str:
    return max(titles, key=lambda t: RANK.get(t, 0)) if len(titles) else "Other"


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def assign_ids(staff: pd.DataFrame, alias: pd.DataFrame | None = None) -> pd.DataFrame:
    """Adds coach_id + needs_review to resolved staff rows (team_id, season_year, name, ...)."""
    df = staff.copy()
    df["key"] = df["name"].map(name_key)
    df["coach_id"] = None
    df["needs_review"] = False
    for key, g in df.groupby("key", sort=False):
        base = "c-" + _slug(key)
        if g.groupby("season_year")["team_id"].nunique().max() <= 1:
            df.loc[g.index, "coach_id"] = base
            years = sorted(g["season_year"].unique())
            if len(years) > 1 and max(b - a for a, b in itertools.pairwise(years)) > 2:
                df.loc[g.index, "needs_review"] = True  # long gap: maybe two people
            continue
        # same name at two schools in one season: chain seasons into people by school continuity
        people: list[dict] = []  # {id, team, last}
        for idx, r in g.sort_values(["season_year", "team_id"]).iterrows():
            free = [p for p in people if p["last"] < r["season_year"]]
            cand = [p for p in free if p["team"] == r["team_id"]] or free
            if cand:
                p = max(cand, key=lambda p: (p["team"] == r["team_id"], p["last"]))
            else:
                p = {"id": base if not people else f"{base}-{len(people) + 1}", "team": r["team_id"], "last": 0}
                people.append(p)
            p["team"], p["last"] = r["team_id"], r["season_year"]
            df.at[idx, "coach_id"] = p["id"]
        df.loc[g.index, "needs_review"] = True
    if alias is not None and not alias.empty:
        a = alias.set_index(["team_id", "season_year", "name"])["coach_id"]
        hit = [a.get(k) for k in zip(df["team_id"], df["season_year"], df["name"])]
        df["coach_id"] = [h if isinstance(h, str) and h else c for h, c in zip(hit, df["coach_id"])]
    return df.drop(columns="key")


# ---------------------------------------------------------------------------
# Tenures, moves, trees
# ---------------------------------------------------------------------------

def tenures(df: pd.DataFrame, covered: set[tuple[str, int]]) -> pd.DataFrame:
    """Stints: consecutive seasons at one team (a season the team has no staff data for is bridged)."""
    out = []
    for cid, g in df.sort_values("season_year").groupby("coach_id"):
        stints: list[dict] = []
        for r in g.itertuples():
            s = stints[-1] if stints else None
            bridged = s and s["team_id"] == r.team_id and all(
                (r.team_id, y) not in covered for y in range(s["end_year"] + 1, r.season_year))
            if s and s["team_id"] == r.team_id and (r.season_year == s["end_year"] + 1 or bridged):
                s["end_year"] = r.season_year
                s["titles"].append(r.title_norm)
            else:
                stints.append({"coach_id": cid, "team_id": r.team_id, "start_year": r.season_year,
                               "end_year": r.season_year, "titles": [r.title_norm]})
        for i, s in enumerate(stints):
            out.append({**{k: v for k, v in s.items() if k != "titles"}, "title_norm": best_title(s["titles"]),
                        "first_title_norm": s["titles"][0],
                        "prior_team_id": stints[i - 1]["team_id"] if i else None,
                        "next_team_id": stints[i + 1]["team_id"] if i + 1 < len(stints) else None})
    return pd.DataFrame(out, columns=["coach_id", "team_id", "start_year", "end_year", "title_norm",
                                      "first_title_norm", "prior_team_id", "next_team_id"])


def moves(df: pd.DataFrame, covered: set[tuple[str, int]]) -> pd.DataFrame:
    first_year, last_year = int(df["season_year"].min()), int(df["season_year"].max())
    out = []
    # one row per coach-season: their top role that season
    top = (df.assign(_r=df["title_norm"].map(RANK)).sort_values("_r", ascending=False)
           .drop_duplicates(["coach_id", "season_year"]).sort_values("season_year"))
    for cid, g in top.groupby("coach_id"):
        rows = list(g.itertuples())
        f = rows[0]
        if f.season_year > first_year and (f.team_id, f.season_year - 1) in covered:
            out.append({"coach_id": cid, "season_year": f.season_year, "from_team": None, "to_team": f.team_id,
                        "from_title": None, "to_title": f.title_norm,
                        "kind": "hire_hc" if f.title_norm == "HC" else "new_to_d1"})
        for a, b in itertools.pairwise(rows):
            gap = b.season_year - a.season_year
            same = a.team_id == b.team_id
            if same and a.title_norm == b.title_norm:
                continue
            if b.title_norm == "HC" and (not same or a.title_norm != "HC"):
                kind = "hire_hc"
            elif same:
                kind = "promotion" if RANK.get(b.title_norm, 0) > RANK.get(a.title_norm, 0) else "lateral"
            elif gap > 2:
                kind = "returned"
            else:
                kind = "lateral"
            out.append({"coach_id": cid, "season_year": b.season_year, "from_team": a.team_id, "to_team": b.team_id,
                        "from_title": a.title_norm, "to_title": b.title_norm, "kind": kind})
        z = rows[-1]
        if z.season_year < last_year and (z.team_id, z.season_year + 1) in covered:
            out.append({"coach_id": cid, "season_year": z.season_year + 1, "from_team": z.team_id, "to_team": None,
                        "from_title": z.title_norm, "to_title": None, "kind": "departure"})
    m = pd.DataFrame(out, columns=["coach_id", "season_year", "from_team", "to_team", "from_title", "to_title", "kind"])
    return m.drop_duplicates(["coach_id", "season_year", "kind"])


def tree_edges(df: pd.DataFrame) -> pd.DataFrame:
    heads = df[df["title_norm"] == "HC"][["team_id", "season_year", "coach_id"]].rename(columns={"coach_id": "head_id"})
    asst = df[df["title_norm"].isin(TREE_TITLES)][["team_id", "season_year", "coach_id"]].rename(
        columns={"coach_id": "assistant_id"})
    e = heads.merge(asst, on=["team_id", "season_year"])
    e = e[e["head_id"] != e["assistant_id"]]
    if e.empty:
        return pd.DataFrame(columns=["head_id", "assistant_id", "team_id", "seasons", "first_year", "last_year", "graduated"])
    g = (e.groupby(["head_id", "assistant_id", "team_id"])["season_year"]
         .agg(seasons="nunique", first_year="min", last_year="max").reset_index())
    hc_first = df[df["title_norm"] == "HC"].groupby("coach_id")["season_year"].min()
    g["graduated"] = [bool(c in hc_first and hc_first[c] > ly) for c, ly in zip(g["assistant_id"], g["last_year"])]
    return g


def summary(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["season_year", "sort_order"])
    last = df.assign(_r=df["title_norm"].map(RANK)).sort_values(["season_year", "_r"]).groupby("coach_id").tail(1)
    agg = df.groupby("coach_id").agg(name=("name", "last"), first_seen=("season_year", "min"),
                                     last_seen=("season_year", "max"), n_schools=("team_id", "nunique"),
                                     needs_review=("needs_review", "max"))
    agg["head_coach_years"] = df[df["title_norm"] == "HC"].groupby("coach_id")["season_year"].nunique()
    agg["head_coach_years"] = agg["head_coach_years"].fillna(0).astype(int)
    cur = last.set_index("coach_id")
    agg["current_team_id"] = cur["team_id"]
    agg["current_title"] = cur["title"]
    agg["current_title_norm"] = cur["title_norm"]
    img = df.dropna(subset=["image_url"]).groupby("coach_id")["image_url"].last()
    agg["image_url"] = img
    return agg.reset_index()


RESOLVED_COLS = ["team_id", "season_year", "name", "coach_id", "title", "title_norm", "is_recruiting", "sort_order",
                 "email", "phone", "image_url", "bio_url", "source", "url", "provenance", "inferred", "override"]


def build() -> dict:
    """Recompute staff_resolved and every derived coach table from the raw listings (one short write)."""
    from app import staff_integrity as si
    from app.db import upsert_df

    with connect() as con:
        raw = con.execute("SELECT * FROM official_staff").df()
        overrides = con.execute("SELECT * FROM staff_overrides").df()
        alias = con.execute("SELECT * FROM coach_alias").df()
        attempted = set(con.execute("SELECT team_id, season_year FROM roster_coverage").fetchall())
    if raw.empty and overrides.empty:
        return {"coaches": 0}
    raw["sort_order"] = raw["sort_order"].fillna(99)
    res = si.resolve(raw, overrides, set(zip(alias["team_id"], alias["season_year"], alias["name"])))
    df = assign_ids(res.live, alias)
    covered = set(zip(df["team_id"], df["season_year"]))
    ten, mv, tr, sm = tenures(df, covered), moves(df, covered), tree_edges(df), summary(df)
    seasons = si.season_confidence(df, res.excluded, attempted)
    resolved = df.reindex(columns=RESOLVED_COLS)
    with connect() as con:
        for t in ("staff_resolved", "staff_excluded", "coaches", "coach_tenures", "coach_moves", "coach_tree_edges",
                  "staff_seasons"):
            con.execute(f"DELETE FROM {t}")
        upsert_df(con, "staff_resolved", resolved)
        upsert_df(con, "staff_excluded", res.excluded.drop_duplicates(["team_id", "season_year", "name"]))
        upsert_df(con, "coaches", sm)
        upsert_df(con, "coach_tenures", ten)
        upsert_df(con, "coach_moves", mv)
        upsert_df(con, "coach_tree_edges", tr)
        upsert_df(con, "staff_seasons", seasons)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('coaches_build', CAST(now() AS VARCHAR))")
    excl = res.excluded["reason"].value_counts().to_dict()
    return {"coaches": len(sm), "tenures": len(ten), "moves": len(mv), "tree_edges": len(tr),
            "needs_review": int(sm["needs_review"].sum()), "stale_listings": int(excl.get("stale", 0)),
            "removed_by_override": int(excl.get("removed", 0)), "inferred_rows": int(df["inferred"].sum()),
            "team_seasons": len(seasons), "low_confidence_team_seasons": int((seasons["confidence"] < 60).sum()),
            "median_confidence": float(seasons["confidence"].median())}


# ---------------------------------------------------------------------------
# Backfill: coaches pages for cached seasons whose roster page lists no staff
# ---------------------------------------------------------------------------

def fetch_missing(teams: list[str] | None = None, years: list[int] | None = None, workers: int = 6,
                  max_minutes: float | None = None, log=print, retry_missing: bool = False,
                  complete: bool = False) -> dict:
    """Fetch coaches pages for cached seasons. `retry_missing` tries remembered misses again (new sources get added);
    `complete` also fetches where the roster page already lists some staff, to pick up support staff it leaves out."""
    import json
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from app.etl import ingest_rosters as ir

    sites = ir.read_sites()
    if teams:
        sites = sites[sites["team_id"].isin(teams) | sites["name"].isin(teams)]
    years = years or ir.SEASONS
    deadline = time.monotonic() + max_minutes * 60 if max_minutes else None
    pol = ir.Polite()

    def one(site: dict) -> int:
        got = 0
        roster_url = ir.roster_url_for(site)
        for y in years:
            if deadline is not None and time.monotonic() > deadline:
                break
            m = ir._meta(site["team_id"], y)
            marker = ir.RAW / site["team_id"] / f"{y}.coaches.json"
            if not m or m.get("status") != "found" or ir._staff_path(site["team_id"], y).exists():
                continue
            if marker.exists() and not (retry_missing and not json.loads(marker.read_text()).get("found")):
                continue
            rows, _ = ir.staff_rows(site["team_id"], y, m)
            if rows and not complete:
                continue
            ok = ir._fetch_staff_page(pol, site, y, roster_url)
            if ok is None:
                continue  # couldn't look (no URL / network error): don't remember a miss
            marker.write_text(json.dumps({"found": ok, "attempted_at": ir._now()}))
            got += ok
        return got

    total = 0
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(one, s): s["name"] for s in sites.to_dict("records")}
        for f in as_completed(futs):
            try:
                k = f.result()
            except Exception as e:  # noqa: BLE001
                log(f"{futs[f]}: failed {e}")
                continue
            total += k
            if k:
                log(f"{futs[f]}: {k} staff pages")
    return {"staff_pages": total}
