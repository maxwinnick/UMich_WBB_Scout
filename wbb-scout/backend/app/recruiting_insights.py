"""Grade vs rank, and where Stars actually come from (including players outside ESPN's data).

Answers two questions from Sean:
  1. Is ESPN's *grade* a better expectation than its rank? (#8 vs #9 isn't the same gap as #48 vs #49.)
  2. Are players outside the ESPN top 100 — or never listed at all — who became Stars counted?
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import data_version, views
from app.features.success import (
    career_outcomes,
    expected_by_grade,
    expected_by_rank,
    tier,
)

RANK_BANDS = [(1, 5), (6, 10), (11, 25), (26, 50), (51, 75), (76, 100), (101, 150), (151, 400)]
STATUS_ORDER = ["ESPN top 100", "ESPN 101+", "Unlisted (US)", "International"]


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    m = a.notna() & b.notna()
    return None if m.sum() < 10 else float(a[m].rank().corr(b[m].rank()))


@lru_cache(maxsize=4)
def _grade_vs_rank(_v: float, w_grade: float) -> dict:
    r = views().recruits
    r = r.dropna(subset=["synergy_player_id", "outcome_pct"]).copy()
    r["grade"] = r["grade"].where(r["grade"] > 0)
    mature = r[r["class_year"] <= views().seasons["season_year"].max() - 2]

    # leave-one-class-out: fit the expectation on the other classes, score the held-out class
    errs = {"rank": [], "grade": [], "blend": []}
    for cy in sorted(mature["class_year"].unique()):
        train, test = mature[mature["class_year"] != cy], mature[mature["class_year"] == cy]
        both = pd.concat([train, test])
        er = expected_by_rank(both["rank"].where(both.index.isin(train.index) | True), both["outcome_pct"].where(both.index.isin(train.index)))
        eg = expected_by_grade(both["grade"], both["outcome_pct"].where(both.index.isin(train.index)))
        er_t, eg_t = er.loc[test.index], eg.loc[test.index]
        y = test["outcome_pct"]
        errs["rank"] += list((y - er_t).abs().dropna())
        errs["grade"] += list((y - eg_t).abs().dropna())
        errs["blend"] += list((y - (0.5 * er_t + 0.5 * eg_t)).abs().dropna())

    by_grade = (r.dropna(subset=["grade"]).groupby("grade")
                  .agg(n=("outcome_pct", "size"), outcome=("outcome_pct", "mean"),
                       star_rate=("tier", lambda t: (t == "Star").mean()), best_rank=("rank", "min"),
                       worst_rank=("rank", "max")).reset_index().sort_values("grade", ascending=False))
    by_grade = by_grade[(by_grade["n"] >= 5) & (by_grade["grade"] >= 80)]
    r["rank_band"] = pd.cut(r["rank"], [b[0] - 1 for b in RANK_BANDS] + [RANK_BANDS[-1][1]],
                            labels=[f"{a}–{b}" if b < 400 else f"{a}+" for a, b in RANK_BANDS])
    by_rank = (r.groupby("rank_band", observed=True)
                 .agg(n=("outcome_pct", "size"), outcome=("outcome_pct", "mean"),
                      star_rate=("tier", lambda t: (t == "Star").mean()),
                      grades=("grade", lambda g: f"{int(g.min())}–{int(g.max())}" if g.notna().any() else "—"))
                 .reset_index().astype({"rank_band": str}))
    # outcome lost per one-spot drop in rank, between neighbouring bands (Sean: #8 vs #9 isn't #48 vs #49)
    mids = {f"{a}–{b}" if b < 400 else f"{a}+": (a + min(b, 200)) / 2 for a, b in RANK_BANDS}
    steps = []
    br = by_rank.set_index("rank_band")
    labels = [lb for lb in mids if lb in br.index]
    for a, b in zip(labels, labels[1:]):
        per = (br.loc[a, "outcome"] - br.loc[b, "outcome"]) / (mids[b] - mids[a])
        steps.append({"from": a, "to": b, "points_per_rank": round(float(per), 2)})

    return {
        "n": len(r), "n_mature": len(mature),
        "spearman": {"rank": _spearman(-r["rank"], r["outcome_pct"]), "grade": _spearman(r["grade"], r["outcome_pct"])},
        "loco_mae": {k: (round(float(np.mean(v)), 2) if v else None) for k, v in errs.items()},
        "current_grade_weight": w_grade,
        "by_grade": by_grade.round(3).to_dict("records"),
        "by_rank_band": by_rank.round(3).to_dict("records"),
        "rank_steps": steps,
    }


def grade_vs_rank() -> dict:
    return _grade_vs_rank(data_version(), float((views().settings or {}).get("basis_grade_weight", 1.0)))


@lru_cache(maxsize=2)
def _cohort(_v: float) -> pd.DataFrame:
    """Every D1 player with an estimated HS class, ESPN status, and career outcome."""
    v = views()
    s = v.seasons
    st = v.settings or {}
    first = s.groupby("player_id").agg(name=("name", "last"), first_year=("season_year", "min"),
                                       last_team=("team_name", "last"), seasons=("season_year", "nunique"),
                                       role=("offensive_role", lambda x: x.mode().iloc[0] if x.notna().any() else None))
    # first college season from Synergy careers (college women + JUCO seasons go back to ~2004), which
    # catches transfers who sat out and players already in college before our 2019-20 season data
    from app.db import query_df
    cw = query_df("""SELECT career_id, min(season_year) AS y FROM syn_career_items
                     WHERE league_abbr IN ('CW', 'WJC') AND season_year IS NOT NULL GROUP BY 1""").set_index("career_id")["y"]
    career_first = first.index.to_series().map(cw)
    career_first = career_first.where(career_first >= first["first_year"] - 6)  # implausible stitches (QA issue)
    first["first_college_year"] = pd.concat([first["first_year"], career_first], axis=1).min(axis=1)
    first["est_class"] = first["first_college_year"] - 1
    # official rosters (WS-C eligibility engine): entry year from the class label is the best evidence we have
    first["class_source"] = "first college season"
    try:
        from app.eligibility import table as elig_table
        el = elig_table()
        if not el.empty:
            el = el[el["entry_source"].isin(["roster", "roster_gr"])].dropna(subset=["entry_year"])
            entry = el.drop_duplicates("person_id").set_index("person_id")["entry_year"]
            hit = first.index.isin(entry.index)
            first.loc[hit, "est_class"] = first.index[hit].map(entry).astype(float) - 1
            first.loc[hit, "class_source"] = "official roster"
    except Exception:  # noqa: BLE001 - rosters not loaded yet: keep the career-based estimate
        pass
    first["started_2019_20"] = ((first["first_college_year"] <= s["season_year"].min()) & career_first.isna()
                                & (first["class_source"] != "official roster"))
    # conference of her best season (to separate power-conference stars from mid-major stars)
    from app.analytics import POWER
    peak = s.sort_values("cis_pct", ascending=False).drop_duplicates("player_id").set_index("player_id")
    first["peak_conference"] = peak["conference"]
    first["peak_power"] = peak["conference"].isin(POWER)
    out = career_outcomes(s, st).rename("outcome_pct")
    df = first.join(out)
    df["tier"] = df["outcome_pct"].map(lambda p: tier(p, st))

    rec = v.recruits.dropna(subset=["synergy_player_id"]).drop_duplicates("synergy_player_id").set_index("synergy_player_id")
    # ESPN recruits that never got linked to Synergy: fall back to an exact normalized-name match
    # within ±1 class year (otherwise e.g. a top-5 recruit would be miscounted as "never listed")
    from app.db import query_df
    from app.etl.matching import norm_name
    unl = query_df("SELECT name, class_year, rank, grade, committed_school FROM recruits WHERE source = 'espn' AND synergy_player_id IS NULL")
    unl["n"] = unl["name"].map(norm_name)
    unl = unl.drop_duplicates("n", keep=False)  # ambiguous names stay unmatched
    cand = first.assign(n=first["name"].map(norm_name)).reset_index().merge(unl, on="n", how="inner")
    cand = cand[(cand["class_year"] - (cand["first_year"] - 1)).abs() <= 1]
    cand = cand[~cand["player_id"].isin(rec.index)].drop_duplicates("player_id", keep=False).set_index("player_id")
    rec = pd.concat([rec, cand[["class_year", "rank", "grade"]]])
    # second pass for nicknames (Jazzy / Jasmine): same last name + class ±1 + committed school = first D1 team
    from app.etl.matching import norm_school, same_school
    first_team = s.sort_values("season_year").drop_duplicates("player_id").set_index("player_id")["team_name"]
    left = unl[~unl["n"].isin(cand["n"])].copy()
    left["last"] = left["n"].str.split().str[-1]
    f2 = first.assign(last=first["name"].map(norm_name).str.split().str[-1], team=first_team).reset_index()
    f2 = f2[~f2["player_id"].isin(rec.index)]
    m2 = f2.merge(left, on="last", how="inner")
    school_ok = np.array([isinstance(a, str) and isinstance(b, str) and same_school(norm_school(a), norm_school(b))
                          for a, b in zip(m2["committed_school"], m2["team"])], dtype=bool)
    m2 = m2[((m2["class_year"] - (m2["first_year"] - 1)).abs() <= 1).to_numpy() & school_ok]
    m2 = m2.drop_duplicates("player_id", keep=False).set_index("player_id")
    rec = pd.concat([rec, m2[["class_year", "rank", "grade"]]])
    df["espn_rank"] = pd.to_numeric(df.index.to_series().map(rec["rank"]), errors="coerce").astype(float)
    df["espn_grade"] = pd.to_numeric(df.index.to_series().map(rec["grade"]), errors="coerce").astype(float)
    df["class_year"] = df.index.to_series().map(rec["class_year"]).fillna(df["est_class"])
    # without an ESPN class, a 2019-20 starter could be any earlier class
    df["class_uncertain"] = df["started_2019_20"] & df.index.to_series().map(rec["class_year"]).isna()
    try:  # international origin from the pipelines layer (hometown country)
        from app.pipelines import origins
        intl = origins().set_index("player_id")["intl"].fillna(False).astype(bool)
        df["intl"] = df.index.to_series().map(intl).fillna(False).astype(bool)
    except Exception:  # noqa: BLE001
        df["intl"] = False
    df["espn_status"] = np.select(
        [(df["espn_rank"] <= 100).to_numpy(), (df["espn_rank"] > 100).to_numpy(), df["intl"].to_numpy(bool)],
        ["ESPN top 100", "ESPN 101+", "International"], "Unlisted (US)")
    return df.reset_index().rename(columns={"index": "player_id"})


def cohort() -> pd.DataFrame:
    return _cohort(data_version())


def star_sources(min_class: int = 2020, max_class: int | None = None, power_only: bool = False) -> dict:
    df = cohort()
    if power_only:
        df = df[df["peak_power"]]
    last = int(views().seasons["season_year"].max())
    max_class = max_class or last - 2  # need 2+ college seasons to judge
    d = df[(df["class_year"] >= min_class) & (df["class_year"] <= max_class) & ~df["class_uncertain"]]
    stars = d[d["tier"] == "Star"]
    by_class = (stars.groupby(["class_year", "espn_status"]).size().unstack(fill_value=0)
                     .reindex(columns=STATUS_ORDER, fill_value=0).reset_index())
    by_class["class_year"] = by_class["class_year"].astype(int)
    totals = d.groupby("espn_status").agg(players=("player_id", "size"), stars=("tier", lambda t: (t == "Star").sum()))
    totals = totals.reindex(STATUS_ORDER).fillna(0)
    totals["star_rate"] = totals["stars"] / totals["players"].replace(0, np.nan)
    totals["share_of_stars"] = totals["stars"] / max(1, totals["stars"].sum())
    return {
        "classes": [min_class, max_class],
        "n_players": len(d), "n_stars": len(stars),
        "outside_top100_share": float(1 - totals.loc["ESPN top 100", "share_of_stars"]) if len(stars) else None,
        "by_status": totals.reset_index().rename(columns={"index": "espn_status"}).round(3).to_dict("records"),
        "by_class": by_class.to_dict("records"),
        "power_only": power_only,
        "note": "Class is the ESPN class when the player was listed, else her first D1 season minus one. "
                "Unlisted players already in college in 2019-20 are excluded (their class can't be inferred). "
                "Star = 90th+ percentile CIS (all of D1); use power_only for stars whose best season was in a power conference.",
    }


def outside_top100(class_year: int | None = None, status: str | None = None, min_tier: str = "Starter",
                   power_only: bool = False, min_class: int = 2020, max_class: int | None = None,
                   limit: int = 200) -> list[dict]:
    """Players outside ESPN's top 100 (101+, unlisted, international) — by default those who became Starters+."""
    df = cohort()
    max_class = max_class or int(views().seasons["season_year"].max()) - 2  # need 2+ college seasons to judge
    d = df[(df["espn_status"] != "ESPN top 100") & ~df["class_uncertain"] & (df["class_year"] >= min_class)
           & ((df["class_year"] <= max_class) | (df["class_year"] == class_year))]
    if power_only:
        d = d[d["peak_power"]]
    if class_year:
        d = d[d["class_year"] == class_year]
    if status:
        d = d[d["espn_status"] == status]
    keep = {"Star": ["Star"], "Starter": ["Star", "Starter"], "Rotation": ["Star", "Starter", "Rotation"]}.get(min_tier)
    if keep:
        d = d[d["tier"].isin(keep)]
    cols = ["player_id", "name", "class_year", "espn_status", "espn_rank", "espn_grade", "last_team", "role",
            "peak_conference", "seasons", "outcome_pct", "tier"]
    return d.sort_values("outcome_pct", ascending=False)[cols].head(limit).round(1).to_dict("records")
