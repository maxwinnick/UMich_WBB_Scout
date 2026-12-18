"""International (FIBA youth) -> D1 translation model.

Training rows: one per player per FIBA youth competition (U15-U20, >= MIN_MINUTES) played *before* her first
D1 season, for every FIBA player whose Synergy career reaches College Women. US youth national-team players are
in the same pool and anchor the scale (their D1 outcomes are well observed and they face the same opponents).

    features  per-40 box (pts, reb, ast, stl, blk, tov), TS%, usage share of team, team margin in that
              competition, age tier, division, region, competition, height (when known; training mean otherwise)
    targets   freshman-year CIS percentile; career outcome (best 2 of first 4 seasons, `career_outcomes`)

A ridge model with competition one-hots is the default (gradient boosting is fit too and kept only if it wins
leave-one-season-out). A player's projection is the minutes- and recency-weighted mean of her rows'
predictions; the range is the 10th-90th percentile of held-out residuals.

Read the projection as "if she comes to D1": most international players never do, and that choice is not ability.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from app.db import connect, query_df, upsert_df

MIN_MINUTES = 40
STATS = ["pts40", "reb40", "ast40", "stl40", "blk40", "tov40", "ts", "usage", "margin"]
AGE_ORDER = {"U15": 0, "U16": 1, "U17": 2, "U18": 3, "U19": 4, "U20": 5}
AGE_LIMIT = {"U15": 15, "U16": 16, "U17": 17, "U18": 18, "U19": 19, "U20": 20}
MIN_COMP_ROWS = 8          # competitions with fewer training rows share their tier/division/region effects only
MIN_COUNTRY_ROWS = 15      # country effects (team program / pipeline to D1) for countries with enough rows
USE_COUNTRY = False        # tested: country effects raise held-out MAE (21.2 vs 20.6), so off by default
SHRINK_K = 10              # pts/40 factor shrinkage toward the overall factor
PROSPECT_TIERS = {"U18", "U19", "U20"}


# ---------------------------------------------------------------- data
def youth_rows() -> pd.DataFrame:
    """Every FIBA youth player-competition line with per-40 rates, usage share and team margin."""
    b = query_df("""
        SELECT b.*, c.name AS comp, c.age_tier, c.division, c.region, m.career_id
        FROM syn_intl_box b JOIN syn_intl_competitions c USING (comp_id)
        LEFT JOIN (SELECT DISTINCT player_id, career_id FROM syn_intl_careers) m USING (player_id)
        WHERE c.youth AND b.minutes > 0""")
    if b.empty:
        return b
    b["career_id"] = b["career_id"].fillna(b["player_id"])
    grp = b.groupby(["team_id", "season_id", "comp_id"], dropna=False)
    team_poss, team_min = grp["possessions"].transform("sum"), grp["minutes"].transform("sum")
    on_court = b["minutes"] / (team_min / 5)
    b["usage"] = (b["possessions"] / (team_poss * on_court)).replace([np.inf, -np.inf], np.nan).clip(0, 0.6)
    b.loc[b["team_id"].isna(), "usage"] = np.nan
    per40 = 40 / b["minutes"]
    b["pts40"] = b["points"] * per40
    b["reb40"] = (b["off_reb"].fillna(0) + b["def_reb"].fillna(0)) * per40
    for s, c in [("ast40", "assists"), ("stl40", "steals"), ("blk40", "blocks"), ("tov40", "turnovers")]:
        b[s] = b[c].fillna(0) * per40
    tsa = 2 * (b["fga"].fillna(0) + 0.44 * b["fta"].fillna(0))
    b["ts"] = (b["points"] / tsa).where(tsa > 0).clip(0, 1)

    g = query_df("SELECT season_id, comp_id, home_team_id, away_team_id, home_score, away_score FROM syn_intl_games "
                 "WHERE home_score IS NOT NULL AND away_score IS NOT NULL")
    if not g.empty:
        d = g["home_score"] - g["away_score"]
        m = pd.concat([
            pd.DataFrame({"season_id": g["season_id"], "comp_id": g["comp_id"], "team_id": g["home_team_id"], "margin": d}),
            pd.DataFrame({"season_id": g["season_id"], "comp_id": g["comp_id"], "team_id": g["away_team_id"], "margin": -d}),
        ]).groupby(["season_id", "comp_id", "team_id"])["margin"].mean().reset_index()
        b = b.merge(m, on=["season_id", "comp_id", "team_id"], how="left")
    else:
        b["margin"] = np.nan
    b["birth_year_max"] = b["season_year"] - b["age_tier"].map(AGE_LIMIT)  # born this year or later
    return b


def d1_links() -> pd.DataFrame:
    """career_id -> D1 person id (as used by analytics views), first CW season, and other leagues."""
    ci = query_df("SELECT career_id, player_id, season_year, league_abbr FROM syn_intl_careers")
    if ci.empty:
        return pd.DataFrame(columns=["career_id", "d1_player_id", "first_cw_year", "other_leagues"])
    pmap = query_df("SELECT player_id, career_id AS person FROM syn_player_map").set_index("player_id")["person"]
    cw = ci[ci["league_abbr"] == "CW"].copy()
    cw["person"] = cw["player_id"].map(pmap).fillna(cw["player_id"])
    first = cw.groupby("career_id")["season_year"].min().rename("first_cw_year")
    person = cw.groupby("career_id")["person"].agg(lambda x: x.mode().iloc[0]).rename("d1_player_id")
    other = (ci[~ci["league_abbr"].isin(["NW", "CW"])].groupby("career_id")["league_abbr"]
             .agg(lambda x: ",".join(sorted(set(x.dropna())))).rename("other_leagues"))
    out = pd.concat([person, first, other], axis=1).reset_index().rename(columns={"index": "career_id"})
    return out


def other_people(known: set[str], links: pd.DataFrame, d1: pd.DataFrame) -> pd.DataFrame:
    """Everyone with a FIBA line who gets no projection row: senior-only national-team players, and youth players
    who never reached MIN_MINUTES in an event before college. They carry no stats or projection, only enough to be
    found by name and to have a page (status 'Senior' when she has a senior line, else 'Other', 'D1' if linked)."""
    b = query_df("""
        SELECT coalesce(m.career_id, b.player_id) AS career_id, b.name, b.country, b.season_year, b.minutes,
               b.comp_id, c.name AS comp, c.age_tier, c.division, c.region, c.youth
        FROM syn_intl_box b JOIN syn_intl_competitions c USING (comp_id)
        LEFT JOIN (SELECT DISTINCT player_id, career_id FROM syn_intl_careers) m USING (player_id)
        WHERE coalesce(b.games, 0) > 0""")
    b = b[~b["career_id"].isin(known)]
    if b.empty:
        return pd.DataFrame()
    b["senior"] = ~b["youth"].astype(bool)
    head = (b.sort_values(["season_year", "senior", "minutes"], ascending=False).drop_duplicates("career_id")
            .set_index("career_id"))
    out = head[["name", "country", "comp_id", "comp", "age_tier", "division", "region"]].copy()
    g = b.groupby("career_id")
    out["last_fiba_year"] = g["season_year"].max()
    out["any_senior"] = g["senior"].any()
    out = out.join(links.set_index("career_id")[["d1_player_id", "first_cw_year", "other_leagues"]])
    out = out.join(d1[["fresh_pct", "outcome_pct", "outcome_tier", "d1_first_team", "d1_last_team", "d1_seasons"]],
                   on="d1_player_id")
    out["status"] = np.select([out["first_cw_year"].notna(), out["any_senior"]], ["D1", "Senior"], "Other")
    out["youth_minutes"] = 0.0     # no qualifying youth minutes: keeps her off the projection boards
    out["in_training"] = False
    out = out.rename(columns={"comp_id": "best_comp_id", "comp": "best_comp", "first_cw_year": "d1_first_year"})
    out.index.name = "career_id"
    return out.drop(columns="any_senior").reset_index()


def _d1_frames():
    from app.analytics import views
    from app.features.success import active_settings, career_outcomes, tier

    v = views()
    s = v.seasons
    st = active_settings()
    out = career_outcomes(s, st).rename("outcome_pct")
    first_season = s.sort_values("season_year").drop_duplicates("player_id")
    fresh = first_season.set_index("player_id")
    d1 = pd.DataFrame({
        "first_year_data": fresh["season_year"], "fresh_pct": fresh["cis_pct"],
        "fresh_pts40": (fresh["points"] / fresh["minutes"] * 40).where(fresh["minutes"] >= 100),
        "d1_first_team": fresh["team_name"],
    })
    agg = s.sort_values("season_year").groupby("player_id").agg(
        d1_last_team=("team_name", "last"), d1_seasons=("season_year", "nunique"), d1_name=("name", "last"),
        d1_height=("height_in", "max"))
    d1 = d1.join(agg).join(out)
    d1["outcome_tier"] = d1["outcome_pct"].map(lambda p: tier(p, st))
    return d1


def _heights() -> pd.Series:
    """Height by D1 person id: Synergy season rows, then ESPN athletes via the pipelines name/school match."""
    h = pd.Series(dtype=float)
    try:
        from app.analytics import data_version
        from app.pipelines import _match

        person, _ = _match(data_version())
        ea = query_df("SELECT espn_athlete_id, height_in, position FROM espn_athletes")
        m = person.merge(ea, on="espn_athlete_id")
        h = m.set_index("player_id")["height_in"]
        h = h[~h.index.duplicated()]
    except Exception as e:  # noqa: BLE001 - heights are optional
        print(f"heights unavailable: {e}")
    return h


# ---------------------------------------------------------------- model
def _design(rows: pd.DataFrame, comps: list[str], means: dict, sds: dict, height_mean: float,
            countries: list[str] = ()) -> np.ndarray:
    X = []
    for c in STATS:
        X.append(((rows[c].astype(float).fillna(means[c]) - means[c]) / sds[c]).to_numpy())
    hgt = rows["height_in"].astype(float).fillna(height_mean) if "height_in" in rows else pd.Series(height_mean, index=rows.index)
    X.append(((hgt - height_mean) / 3.0).to_numpy())
    for t in ["U15", "U16", "U17", "U19", "U20"]:  # U18 baseline
        X.append((rows["age_tier"] == t).astype(float).to_numpy())
    for d in ["B", "C"]:
        X.append((rows["division"] == d).astype(float).to_numpy())
    for r in ["Americas", "Asia", "Africa", "Oceania", "World"]:  # Europe baseline
        X.append((rows["region"] == r).astype(float).to_numpy())
    for c in comps:
        X.append((rows["comp_id"] == c).astype(float).to_numpy())
    for c in countries:
        X.append((rows["country"] == c).astype(float).to_numpy())
    return np.column_stack(X)


class TranslationModel:
    """Ridge with competition effects; one per target."""

    def __init__(self, alpha: float = 10.0, kind: str = "ridge", country_effects: bool = USE_COUNTRY):
        self.alpha, self.kind, self.country_effects = alpha, kind, country_effects

    def fit(self, rows: pd.DataFrame, y: pd.Series, w: pd.Series | None = None) -> TranslationModel:
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.linear_model import Ridge

        self.means = {c: float(rows[c].mean()) if rows[c].notna().any() else 0.0 for c in STATS}
        self.sds = {c: float(rows[c].std()) or 1.0 for c in STATS}
        self.sds = {c: (v if v and not np.isnan(v) else 1.0) for c, v in self.sds.items()}
        hm = rows["height_in"].mean() if "height_in" in rows else np.nan
        self.height_mean = float(hm) if pd.notna(hm) else 72.0
        vc = rows["comp_id"].value_counts()
        self.comps = sorted(vc[vc >= MIN_COMP_ROWS].index)
        cc = rows["country"].value_counts()
        self.countries = sorted(cc[cc >= MIN_COUNTRY_ROWS].index) if self.country_effects else []
        X = _design(rows, self.comps, self.means, self.sds, self.height_mean, self.countries)
        if self.kind == "gbm":
            self.m = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=250, min_samples_leaf=20)
        else:
            self.m = Ridge(alpha=self.alpha)
        self.m.fit(X, y.to_numpy(), sample_weight=None if w is None else w.to_numpy())
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        X = _design(rows, self.comps, self.means, self.sds, self.height_mean, self.countries)
        return np.clip(self.m.predict(X), 0, 100)


def _row_weight(rows: pd.DataFrame) -> pd.Series:
    """Minutes, with older age tiers (closer to college) counting more."""
    return rows["minutes"].clip(upper=250) * (1 + 0.5 * rows["age_tier"].map(AGE_ORDER).fillna(0))


def person_projection(rows: pd.DataFrame, pred: np.ndarray) -> pd.Series:
    df = rows[["career_id"]].copy()
    df["p"], df["w"] = pred, _row_weight(rows).to_numpy()
    df["pw"] = df["p"] * df["w"]
    g = df.groupby("career_id")
    return g["pw"].sum() / g["w"].sum()


def training_set(rows: pd.DataFrame, links: pd.DataFrame, d1: pd.DataFrame) -> pd.DataFrame:
    t = rows.merge(links, on="career_id").merge(d1, left_on="d1_player_id", right_index=True)
    # first CW season must be inside our CIS window, so the "freshman" season really is her first
    t = t[(t["first_cw_year"] >= 2020) & (t["first_year_data"] == t["first_cw_year"])]
    t = t[(t["season_year"] < t["first_cw_year"]) & (t["minutes"] >= MIN_MINUTES)]
    return t


def loso(t: pd.DataFrame, target: str, kind: str = "ridge", alpha: float = 10.0,
         country_effects: bool = USE_COUNTRY) -> pd.DataFrame:
    """Leave-one-season-out (season = first D1 season): person-level held-out predictions."""
    out = []
    t = t[t[target].notna()]
    for yr in sorted(t["first_cw_year"].unique()):
        tr, te = t[t["first_cw_year"] != yr], t[t["first_cw_year"] == yr]
        if len(tr) < 30 or te.empty:
            continue
        m = TranslationModel(alpha, kind, country_effects).fit(tr, tr[target], _row_weight(tr))
        p = person_projection(te, m.predict(te))
        actual = te.drop_duplicates("career_id").set_index("career_id")[target]
        out.append(pd.DataFrame({"pred": p, "actual": actual.reindex(p.index), "season": yr}))
    return pd.concat(out) if out else pd.DataFrame(columns=["pred", "actual", "season"])


def metrics(h: pd.DataFrame) -> dict:
    from scipy.stats import spearmanr

    if h.empty:
        return {}
    e = h["pred"] - h["actual"]
    base = (h["actual"] - h["actual"].mean()).abs().mean()
    by = {int(s): round(float((g["pred"] - g["actual"]).abs().mean()), 1) for s, g in h.groupby("season")}
    return {"n": len(h), "mae": round(float(e.abs().mean()), 2), "rmse": round(float(np.sqrt((e ** 2).mean())), 2),
            "baseline_mae": round(float(base), 2),
            "r2": round(float(1 - (e ** 2).sum() / ((h["actual"] - h["actual"].mean()) ** 2).sum()), 3),
            "spearman": round(float(spearmanr(h["pred"], h["actual"]).statistic), 3), "mae_by_season": by,
            "resid_p10": round(float(np.percentile(-e, 10)), 1), "resid_p90": round(float(np.percentile(-e, 90)), 1)}


def calibration(h: pd.DataFrame, bins: int = 5) -> list[dict]:
    if len(h) < bins * 3:
        return []
    q = pd.qcut(h["pred"], bins, duplicates="drop")
    return [{"pred": round(float(g["pred"].mean()), 1), "actual": round(float(g["actual"].mean()), 1), "n": len(g)}
            for _, g in h.groupby(q, observed=True)]


def _position(p: pd.DataFrame) -> pd.Series:
    """Rough G / W / F from the box profile (no listed positions for FIBA players)."""
    r = p["ast40"] / (p["reb40"] + 1)
    return pd.Series(np.select([r >= 0.33, (r < 0.16) | (p["blk40"] >= 2.0)], ["G", "F"], "W"), index=p.index)


# ---------------------------------------------------------------- build
def build() -> dict:
    rows = youth_rows()
    if rows.empty:
        return {"error": "no FIBA youth data; run `wbb intl ingest` first"}
    links = d1_links()
    d1 = _d1_frames()
    heights = _heights()
    d1["height_in"] = d1["d1_height"].astype(float).where(d1["d1_height"].astype(float) > 50)
    d1["height_in"] = d1["height_in"].fillna(heights.reindex(d1.index))
    d1 = d1.drop(columns=["d1_height"], errors="ignore")

    t = training_set(rows, links, d1)
    results: dict = {"training_rows": len(t), "training_players": int(t["career_id"].nunique()),
                     "usa_training_players": int(t.loc[t["country"] == "USA", "career_id"].nunique())}

    # model choice + alpha by LOSO on the freshman target
    trials = {}
    for kind, alpha in [("ridge", 3.0), ("ridge", 10.0), ("ridge", 30.0), ("gbm", 0.0)]:
        trials[(kind, alpha)] = metrics(loso(t, "fresh_pct", kind, alpha))
    best = min(trials, key=lambda k: trials[k].get("mae", 1e9))
    kind, alpha = best
    country_mae = metrics(loso(t, "fresh_pct", kind, alpha, country_effects=True)).get("mae") if kind == "ridge" else None
    results["model"] = {"kind": kind, "alpha": alpha, "country_effects": USE_COUNTRY,
                        "trials": {**{f"{k}:{a}": v.get("mae") for (k, a), v in trials.items()},
                                   f"{kind}:{alpha}+country": country_mae}}

    models, held = {}, {}
    to = t[(t["first_cw_year"] <= 2024)]
    for target, data in [("fresh_pct", t), ("outcome_pct", to)]:
        data = data[data[target].notna()]
        h = loso(data, target, kind, alpha)
        held[target] = h
        results[target] = {**metrics(h), "calibration": calibration(h)}
        models[target] = TranslationModel(alpha, kind).fit(data, data[target], _row_weight(data))
    # US anchor check: are US youth players projected on the same scale?
    hf = held["fresh_pct"].join(t.drop_duplicates("career_id").set_index("career_id")["country"])
    results["fresh_pct"]["bias_usa"] = round(float((hf.loc[hf["country"] == "USA", "pred"] - hf.loc[hf["country"] == "USA", "actual"]).mean()), 1) if (hf["country"] == "USA").any() else None
    results["fresh_pct"]["bias_intl"] = round(float((hf.loc[hf["country"] != "USA", "pred"] - hf.loc[hf["country"] != "USA", "actual"]).mean()), 1) if (hf["country"] != "USA").any() else None

    # ---- every FIBA person: projection, headline line, status
    rows = rows.merge(links, on="career_id", how="left")
    rows = rows.merge(d1[["height_in"]], left_on="d1_player_id", right_index=True, how="left")
    pre = rows[(rows["minutes"] >= MIN_MINUTES) & (rows["first_cw_year"].isna() | (rows["season_year"] < rows["first_cw_year"]))]
    proj = {}
    for target, m in models.items():
        p = person_projection(pre, m.predict(pre))
        lo, hi = results[target].get("resid_p10", -15), results[target].get("resid_p90", 15)
        proj[target] = pd.DataFrame({"p": p, "lo": (p + lo).clip(0, 100), "hi": (p + hi).clip(0, 100)})

    pre = pre.assign(_tier=pre["age_tier"].map(AGE_ORDER))
    head = (pre.sort_values(["season_year", "_tier", "minutes"], ascending=False).drop_duplicates("career_id")
            .set_index("career_id"))
    tot = pre.groupby("career_id").agg(youth_minutes=("minutes", "sum"), last_fiba_year=("season_year", "max"),
                                       birth_year_est=("birth_year_max", "max"))
    agg_cols = ["points", "off_reb", "def_reb", "assists", "steals", "blocks", "turnovers", "fga", "fta", "minutes"]
    sums = pre.groupby("career_id")[agg_cols].sum()
    per = pd.DataFrame(index=sums.index)
    per["pts40"] = sums["points"] / sums["minutes"] * 40
    per["reb40"] = (sums["off_reb"] + sums["def_reb"]) / sums["minutes"] * 40
    per["ast40"] = sums["assists"] / sums["minutes"] * 40
    per["stl40"] = sums["steals"] / sums["minutes"] * 40
    per["blk40"] = sums["blocks"] / sums["minutes"] * 40
    per["tov40"] = sums["turnovers"] / sums["minutes"] * 40
    per["ts"] = (sums["points"] / (2 * (sums["fga"] + 0.44 * sums["fta"]))).replace([np.inf], np.nan)
    per["usage"] = pre.groupby("career_id").apply(lambda g: np.average(g["usage"].fillna(0.2), weights=g["minutes"]),
                                                  include_groups=False)

    ppl = head[["name", "country", "comp_id", "comp", "age_tier", "division", "region", "d1_player_id",
                "first_cw_year", "other_leagues", "height_in"]].join(tot).join(per)
    ppl = ppl.join(d1[["fresh_pct", "outcome_pct", "outcome_tier", "d1_first_team", "d1_last_team", "d1_seasons"]],
                   on="d1_player_id")
    ppl["position"] = _position(ppl)
    this_year = int(rows["season_year"].max())
    in_d1 = ppl["first_cw_year"].notna()
    young = ppl["birth_year_est"] >= this_year - 20
    recent = ppl["last_fiba_year"] >= this_year - 3
    ppl["status"] = np.select([in_d1, ~in_d1 & young & recent & ppl["age_tier"].isin(PROSPECT_TIERS)],
                              ["D1", "Prospect"], "Other")
    ppl["in_training"] = ppl.index.isin(t["career_id"])
    for target, short in [("fresh_pct", "proj_fresh"), ("outcome_pct", "proj_outcome")]:
        ppl[short] = proj[target]["p"].reindex(ppl.index)
        ppl[f"{short}_lo"] = proj[target]["lo"].reindex(ppl.index)
        ppl[f"{short}_hi"] = proj[target]["hi"].reindex(ppl.index)
    ppl = ppl.rename(columns={"comp_id": "best_comp_id", "comp": "best_comp", "first_cw_year": "d1_first_year"})
    ppl.index.name = "career_id"
    ppl = ppl.reset_index()

    # ---- similar past players (kNN on standardized person profile, training pool only)
    feats = ["pts40", "reb40", "ast40", "stl40", "blk40", "tov40", "ts", "usage"]
    Z = ppl[feats].astype(float)
    mu, sd = Z.mean(), Z.std().replace(0, 1)
    Z = ((Z - mu) / sd).fillna(0)
    Z["tier"] = ppl["age_tier"].map(AGE_ORDER).fillna(3) * 0.6
    Z["div"] = ppl["division"].map({"A": 0, "B": 1, "C": 2}).fillna(0) * 0.8
    pool = ppl.index[ppl["in_training"] & ppl["fresh_pct"].notna()]
    P = Z.loc[pool].to_numpy()
    sim = []
    targets = ppl.index[ppl["status"].isin(["Prospect", "D1"]) | ppl["proj_fresh"].notna()]
    for i in targets:
        d = np.sqrt(((P - Z.loc[i].to_numpy()) ** 2).sum(axis=1))
        order = np.argsort(d)
        k = 0
        for j in order:
            if pool[j] == i:
                continue
            k += 1
            sim.append({"career_id": ppl.at[i, "career_id"], "rank": k, "comp_career_id": ppl.at[pool[j], "career_id"],
                        "distance": round(float(d[j]), 3)})
            if k == 5:
                break

    # ---- competition strength / translation factors
    m = models["fresh_pct"]
    ref = pd.DataFrame([{c: m.means[c] for c in STATS}])
    ref["pts40"] = 15.0
    comps = query_df("SELECT * FROM syn_intl_competitions WHERE youth")
    cs = []
    t_person = t.drop_duplicates(["career_id", "comp_id"])
    overall_factor = (t_person["fresh_pts40"].mean() / t_person["pts40"].mean()) if not t_person.empty else np.nan
    all_people = rows[rows["minutes"] >= MIN_MINUTES].drop_duplicates(["career_id", "comp_id"])
    for c in comps.itertuples():
        pc = all_people[all_people["comp_id"] == c.comp_id]
        if pc.empty:
            continue
        tc = t_person[t_person["comp_id"] == c.comp_id]
        fp = tc.dropna(subset=["fresh_pts40", "pts40"])
        raw = fp["fresh_pts40"].mean() / fp["pts40"].mean() if len(fp) and fp["pts40"].mean() > 0 else np.nan
        factor = ((len(fp) * raw + SHRINK_K * overall_factor) / (len(fp) + SHRINK_K)) if len(fp) else overall_factor
        r = ref.assign(comp_id=c.comp_id, age_tier=c.age_tier, division=c.division, region=c.region)
        linked = pc["first_cw_year"].notna()
        oc = tc.drop_duplicates("career_id")["outcome_pct"].dropna()
        cs.append({"comp_id": c.comp_id, "name": c.name, "age_tier": c.age_tier, "division": c.division,
                   "region": c.region, "players": int(pc["career_id"].nunique()),
                   "d1_players": int(pc.loc[linked, "career_id"].nunique()),
                   "d1_rate": round(float(pc.loc[linked, "career_id"].nunique() / pc["career_id"].nunique()), 3),
                   "pts40_factor": round(float(factor), 3) if pd.notna(factor) else None,
                   "ref_proj_fresh": round(float(m.predict(r)[0]), 1),
                   "mean_fresh": round(float(tc.drop_duplicates("career_id")["fresh_pct"].mean()), 1) if len(tc) else None,
                   "mean_outcome": round(float(oc.mean()), 1) if len(oc) else None,
                   "star_rate": round(float((oc >= 90).mean()), 3) if len(oc) else None})
    cs = pd.DataFrame(cs)
    if not cs.empty:
        cs["effect"] = (cs["ref_proj_fresh"] - cs["ref_proj_fresh"].median()).round(1)

    if kind == "ridge":
        names = (STATS + ["height"] + [f"tier:{x}" for x in ["U15", "U16", "U17", "U19", "U20"]]
                 + ["div:B", "div:C"] + [f"region:{x}" for x in ["Americas", "Asia", "Africa", "Oceania", "World"]])
        results["coefficients"] = {n: round(float(v), 2) for n, v in zip(names, m.m.coef_[:len(names)])}
    results["overall_pts40_factor"] = round(float(overall_factor), 3) if pd.notna(overall_factor) else None
    results["people"] = {k: int(v) for k, v in ppl["status"].value_counts().items()}
    results["fiba_people"] = len(ppl)
    results["linked_d1"] = int(ppl["d1_player_id"].notna().sum())
    results["built_at"] = pd.Timestamp.utcnow().isoformat()

    extra = other_people(set(ppl["career_id"]), links, d1)
    results["other_people"] = {k: int(v) for k, v in extra["status"].value_counts().items()} if not extra.empty else {}

    cols = [c for c in query_df("SELECT * FROM intl_players LIMIT 0").columns]
    with connect() as con:
        con.execute("DELETE FROM intl_players")
        upsert_df(con, "intl_players", ppl[[c for c in cols if c in ppl.columns]])
        if not extra.empty:
            upsert_df(con, "intl_players", extra[[c for c in cols if c in extra.columns]])
        con.execute("DELETE FROM intl_comp_strength")
        if not cs.empty:
            upsert_df(con, "intl_comp_strength", cs)
        con.execute("DELETE FROM intl_similar")
        if sim:
            upsert_df(con, "intl_similar", pd.DataFrame(sim))
        con.execute("INSERT OR REPLACE INTO intl_model_meta VALUES ('results', ?)", [json.dumps(results, default=str)])
    return {k: v for k, v in results.items() if k not in ("coefficients",)}


# ---------------------------------------------------------------- reads (API + tools)
PLAYER_COLS = ("career_id, name, country, status, best_comp_id, best_comp, age_tier, division, region, last_fiba_year, "
               "birth_year_est, youth_minutes, position, height_in, pts40, reb40, ast40, stl40, blk40, tov40, ts, usage, "
               "proj_fresh, proj_fresh_lo, proj_fresh_hi, proj_outcome, proj_outcome_lo, proj_outcome_hi, "
               "d1_player_id, d1_first_year, d1_first_team, d1_last_team, d1_seasons, fresh_pct, outcome_pct, outcome_tier, "
               "in_training, other_leagues")


def summary() -> dict:
    meta = query_df("SELECT value FROM intl_model_meta WHERE key = 'results'")
    res = json.loads(meta["value"].iloc[0]) if not meta.empty else {}
    counts = query_df("""SELECT (SELECT count(*) FROM syn_intl_box) AS box_rows,
                                (SELECT count(DISTINCT player_id) FROM syn_intl_box) AS fiba_player_ids,
                                (SELECT count(*) FROM syn_intl_competitions WHERE youth) AS youth_competitions,
                                (SELECT min(season_year) FROM syn_intl_box) AS first_year,
                                (SELECT max(season_year) FROM syn_intl_box) AS last_year""").iloc[0].to_dict()
    return {**res, "data": counts}


def competitions(age_tier: str | None = None, min_players: int = 1) -> pd.DataFrame:
    q, p = "SELECT * FROM intl_comp_strength WHERE players >= ?", [min_players]
    if age_tier:
        q += " AND age_tier = ?"
        p.append(age_tier)
    return query_df(q + " ORDER BY ref_proj_fresh DESC", p)


def fold(text: str | None) -> str:
    """Lower-case, accents stripped, whitespace collapsed: 'Sarah  Cissé' -> 'sarah cisse'."""
    import unicodedata

    t = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).lower().split())


_FOLDED = "regexp_replace(strip_accents(lower(trim(name))), '\\s+', ' ', 'g')"


def _name_filter(q: str) -> tuple[str, list]:
    """Every word of the query must appear in the name, in any order, accents and spacing ignored."""
    words = fold(q).split()
    return " AND ".join(f"contains({_FOLDED}, ?)" for _ in words) or "TRUE", words


def prospects(status: str | None = "Prospect", comp_id: str | None = None, age_tier: str | None = None,
              country: str | None = None, position: str | None = None, region: str | None = None,
              min_minutes: float = 80, limit: int = 200, q: str | None = None) -> pd.DataFrame:
    """Ranked board. A name query searches every FIBA player: no status, minutes or other filter hides her."""
    if q and fold(q):
        cond, p = _name_filter(q)
        return query_df(f"SELECT {PLAYER_COLS} FROM intl_players WHERE {cond} "
                        "ORDER BY (status = 'Prospect') DESC, proj_fresh DESC NULLS LAST, youth_minutes DESC LIMIT ?",
                        p + [limit])
    q, p = f"SELECT {PLAYER_COLS} FROM intl_players WHERE youth_minutes >= ?", [min_minutes]
    for col, val in [("status", status), ("best_comp_id", comp_id), ("age_tier", age_tier), ("country", country),
                     ("position", position), ("region", region)]:
        if val:
            q += f" AND {col} = ?"
            p.append(val)
    return query_df(q + " ORDER BY proj_fresh DESC NULLS LAST LIMIT ?", p + [limit])


def search(q: str, limit: int = 10, unlinked_only: bool = False) -> pd.DataFrame:
    """FIBA players by name. `unlinked_only` leaves out those with a D1 page of their own."""
    if not fold(q):
        return query_df(f"SELECT {PLAYER_COLS} FROM intl_players LIMIT 0")
    cond, p = _name_filter(q)
    if unlinked_only:
        cond += " AND d1_player_id IS NULL"
    return query_df(f"SELECT {PLAYER_COLS} FROM intl_players WHERE {cond} "
                    f"ORDER BY ({_FOLDED} = ?) DESC, (status = 'Prospect') DESC, last_fiba_year DESC, youth_minutes DESC LIMIT ?",
                    p + [fold(q), limit])


def filters() -> dict:
    df = query_df("SELECT DISTINCT country, age_tier, best_comp_id, best_comp, position, region FROM intl_players "
                  "WHERE status = 'Prospect'")
    comps = df.drop_duplicates("best_comp_id").sort_values("best_comp")
    return {"countries": sorted(df["country"].dropna().unique().tolist()),
            "age_tiers": sorted(df["age_tier"].dropna().unique().tolist(), key=lambda t: AGE_ORDER.get(t, 9)),
            "competitions": [{"comp_id": c, "name": n} for c, n in zip(comps["best_comp_id"], comps["best_comp"])],
            "positions": ["G", "W", "F"], "regions": sorted(df["region"].dropna().unique().tolist())}


def find_player(key: str, by_name: bool = True) -> str | None:
    """career id, FIBA/D1 Synergy player id, D1 person id, or (unless `by_name` is off) a name -> career id."""
    r = query_df("SELECT career_id FROM intl_players WHERE career_id = ? OR d1_player_id = ? LIMIT 1", [key, key])
    if r.empty:
        r = query_df("""SELECT DISTINCT c.career_id FROM syn_intl_careers c JOIN intl_players p USING (career_id)
                        WHERE c.player_id = ? LIMIT 1""", [key])
    if r.empty and by_name:
        r = search(key, 1)
    return None if r.empty else r["career_id"].iloc[0]


def player(key: str, by_name: bool = True) -> dict | None:
    cid = find_player(key, by_name)
    if not cid:
        return None
    row = query_df(f"SELECT {PLAYER_COLS} FROM intl_players WHERE career_id = ?", [cid])
    if row.empty:
        return None
    lines = query_df("""
        SELECT b.season_year, c.name AS comp, c.age_tier, c.division, b.team_name, b.games, b.minutes, b.points,
               b.off_reb + b.def_reb AS rebounds, b.assists, b.steals, b.blocks, b.turnovers,
               b.fgm, b.fga, b.fg3m, b.fg3a, b.ftm, b.fta,
               round(b.points / nullif(2 * (b.fga + 0.44 * b.fta), 0), 3) AS ts,
               round(b.points / nullif(b.minutes, 0) * 40, 1) AS pts40
        FROM syn_intl_box b JOIN syn_intl_competitions c USING (comp_id)
        WHERE b.player_id = ? OR b.player_id IN (SELECT player_id FROM syn_intl_careers WHERE career_id = ?)
        ORDER BY b.season_year, c.age_tier""", [cid, cid])
    sim = query_df(f"""
        SELECT s.rank, s.distance, {', '.join('p.' + c.strip() for c in PLAYER_COLS.split(','))}
        FROM intl_similar s JOIN intl_players p ON p.career_id = s.comp_career_id
        WHERE s.career_id = ? ORDER BY s.rank""", [cid])
    club = query_df("""
        SELECT season_name, season_year, league_abbr, team_name, games, minutes, points,
               off_reb + def_reb AS rebounds, assists, steals, blocks, turnovers, fgm, fga, fg3m, fg3a, ftm, fta, ppp,
               round(points / nullif(2 * (fga + 0.44 * fta), 0), 3) AS ts,
               round(points / nullif(minutes, 0) * 40, 1) AS pts40
        FROM syn_intl_club_box
        WHERE (player_id = ? OR player_id IN (SELECT player_id FROM syn_intl_careers WHERE career_id = ?))
          AND coalesce(games, 0) > 0
        ORDER BY season_year, season_name""", [cid, cid])
    return {"player": row.iloc[0].to_dict(), "lines": lines, "similar": sim, "club": club}
