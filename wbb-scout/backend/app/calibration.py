"""Calibrate the success model with the staff.

Workflow on the Calibration page:
  1. Sean labels players he knows: Success / Solid / Disappointing.
  2. Move the sliders (CIS weights, minimum possessions, outcome window, tier cut-offs)
     and watch agreement with his labels + the downstream findings update live.
  3. "Fit to labels" grid-searches the weights that best agree with him.
  4. "Apply" saves the settings; every page then uses them.
"""

from __future__ import annotations

import itertools
import json
from functools import lru_cache

import numpy as np
import pandas as pd

from app.analytics import data_version, recruit_view, views
from app.db import connect, query_df
from app.features.success import (
    DEFAULTS,
    active_settings,
    apply_weights,
    career_outcomes,
    cis_components,
)

LABELS = {"Success": 2, "Solid": 1, "Disappointing": 0}


@lru_cache(maxsize=2)
def _components(_v: float) -> pd.DataFrame:
    v = views()
    # reuse the fitted talent parameters so previews only re-weight
    return cis_components(v.raw_ps, v.raw_ts, active_settings(), talent_params=v.talent)


def _clean_settings(st: dict | None) -> dict:
    out = {**active_settings(), **{k: float(v) for k, v in (st or {}).items() if k in DEFAULTS}}
    tot = out["w_wins"] + out["w_impact"] + out["w_context"] + out["w_defense"]
    if tot > 0:  # weights are relative; normalise so they sum to 1
        for k in ("w_wins", "w_impact", "w_context", "w_defense"):
            out[k] = out[k] / tot
    return out


def labels() -> pd.DataFrame:
    return query_df("SELECT * FROM calibration_labels ORDER BY updated_at DESC")


def set_label(player_id: str, name: str, label: str | None, note: str = "", by: str = "Sean") -> None:
    with connect() as con:
        if not label:
            con.execute("DELETE FROM calibration_labels WHERE player_id = ?", [player_id])
        else:
            con.execute("INSERT OR REPLACE INTO calibration_labels VALUES (?, ?, ?, ?, ?, now())",
                        [player_id, name, label, note, by])
    _labels_cache.clear()


_labels_cache: dict = {}


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    m = a.notna() & b.notna()
    if m.sum() < 4 or a[m].nunique() < 2 or b[m].nunique() < 2:
        return None
    return float(a[m].rank().corr(b[m].rank()))


def evaluate(st: dict | None = None, detail: bool = True) -> dict:
    st = _clean_settings(st)
    comp = _components(data_version())
    seasons = apply_weights(comp, st)
    v = views()
    out: dict = {"settings": st}

    lab = labels()
    career = career_outcomes(seasons, st)
    if not lab.empty:
        lab = lab.copy()
        lab["outcome_pct"] = lab["player_id"].map(career)
        lab["ordinal"] = lab["label"].map(LABELS)
        lab["model_tier"] = pd.cut(lab["outcome_pct"], [-1, st["tier_rotation"], st["tier_starter"], 101],
                                   labels=["Disappointing", "Solid", "Success"]).astype(str)
        agree = (lab["model_tier"] == lab["label"])
        out["labels"] = {
            "n": len(lab), "spearman": _spearman(lab["ordinal"], lab["outcome_pct"]),
            "accuracy": float(agree.mean()) if len(lab) else None,
            "rows": lab.assign(agree=agree)[["player_id", "name", "label", "note", "outcome_pct", "model_tier", "agree"]]
                      .to_dict("records"),
        }
    else:
        out["labels"] = {"n": 0, "spearman": None, "accuracy": None, "rows": []}

    if not detail:
        return out

    rec = recruit_view(v.rec_base, seasons, st, v.aau, v.wnba)
    linked = rec.dropna(subset=["synergy_player_id"])
    out["rank_spearman"] = None if linked.empty else -float(linked[["rank", "outcome_pct"]].corr(method="spearman").iloc[0, 1])
    out["tiers"] = linked["tier"].value_counts().to_dict()
    by_role = (linked.dropna(subset=["college_role", "value_over_rank"]).groupby("college_role")["value_over_rank"]
                     .agg(["mean", "count"]).reset_index())
    out["by_role"] = by_role[by_role["count"] >= 10].sort_values("mean", ascending=False).round(2).to_dict("records")
    mature = linked[linked["class_year"] <= seasons["season_year"].max() - 3]
    cols = ["synergy_player_id", "name", "class_year", "rank", "outcome_pct", "value_over_rank", "college_role"]
    out["steals"] = mature.nlargest(6, "value_over_rank")[cols].round(1).to_dict("records")
    out["misses"] = mature.nsmallest(6, "value_over_rank")[cols].round(1).to_dict("records")
    # how much each player's outcome moves vs the saved model (helps Sean see the effect of a slider)
    base = active_settings()
    if any(abs(base[k] - st[k]) > 1e-9 for k in DEFAULTS):
        base_out = recruit_view(v.rec_base, apply_weights(comp, base), base, v.aau, v.wnba)
        mv = linked.set_index("synergy_player_id")["outcome_pct"] - base_out.dropna(subset=["synergy_player_id"]).set_index(
            "synergy_player_id")["outcome_pct"]
        mv = mv.dropna()
        names = linked.set_index("synergy_player_id")["name"]
        top = mv.abs().sort_values(ascending=False).head(8).index
        out["movers"] = [{"player_id": i, "name": names.get(i), "delta": round(float(mv[i]), 1)} for i in top]
    else:
        out["movers"] = []
    return out


def fit(step: float = 0.1) -> dict:
    """Grid-search CIS weights + min possessions to best match the staff's labels."""
    lab = labels()
    if len(lab) < 8:
        return {"error": "Label at least 8 players (mix of Success / Solid / Disappointing) before fitting."}
    full = _components(data_version())
    comp = full[[c for c in ("player_id", "season_id", "season_year", "possessions", "z_wins", "z_impact", "z_ctx",
                             "z_def", "z_tnt", "tnt_pct") if c in full]]
    ids = set(lab["player_id"])
    base = active_settings()
    grid = [x / 10 for x in range(0, 11, int(step * 10))]
    best = None
    tried = 0
    for ww, wi, wc in itertools.product(grid, grid, grid):
        wd = round(1 - ww - wi - wc, 6)
        if wd < -1e-9 or wd > 1:
            continue
        for mp in (50, 100, 200):
            st = {**base, "w_wins": ww, "w_impact": wi, "w_context": wc, "w_defense": max(wd, 0), "min_possessions": mp}
            seasons = apply_weights(comp, st)
            career = career_outcomes(seasons[seasons["player_id"].isin(ids)], st)
            o = lab["player_id"].map(career)
            rho = _spearman(lab["label"].map(LABELS), o)
            tried += 1
            if rho is None:
                continue
            # shrink toward the current model: a small label gain shouldn't justify a wild re-weighting
            dist = sum(abs(st[k] - base[k]) for k in ("w_wins", "w_impact", "w_context", "w_defense"))
            score = rho - 0.05 * dist
            if best is None or score > best[2] + 1e-9:
                best = (rho, st, score)
    if best is None:
        return {"error": "Labels need at least two different categories."}
    cur = evaluate(base, detail=False)["labels"]["spearman"]
    note = None
    if cur is not None and best[0] - cur < 0.02:
        note = "The current settings already agree with the labels about as well as any alternative. Add more labels to learn more."
    return {"best": best[1], "spearman": best[0], "current_spearman": cur, "combinations": tried, "note": note,
            "n_labels": len(lab)}


def apply(st: dict) -> dict:
    clean = _clean_settings(st)
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO model_settings VALUES ('active', ?, now())", [json.dumps(clean)])
    data_version(force=True)
    from app import analytics
    analytics._cache.clear()
    return clean


def reset() -> dict:
    with connect() as con:
        con.execute("DELETE FROM model_settings WHERE key = 'active'")
    from app import analytics
    analytics._cache.clear()
    data_version(force=True)
    return dict(DEFAULTS)


def suggestions(limit: int = 40) -> list[dict]:
    """Players worth labeling: well-known recruits from mature classes, mixing hits and misses."""
    v = views()
    r = v.recruits.dropna(subset=["synergy_player_id"])
    r = r[r["class_year"] <= v.seasons["season_year"].max() - 3]
    labeled = set(labels()["player_id"])
    r = r[~r["synergy_player_id"].isin(labeled)]
    top = r[r["rank"] <= 40]
    picks = pd.concat([top.nlargest(limit // 3, "outcome_pct"), top.nsmallest(limit // 3, "outcome_pct"),
                       r.nlargest(limit // 3, "value_over_rank")]).drop_duplicates("synergy_player_id")
    cols = ["synergy_player_id", "name", "class_year", "rank", "committed_school", "final_team", "college_role", "outcome_pct", "tier"]
    return picks[cols].rename(columns={"synergy_player_id": "player_id"}).head(limit).to_dict("records")


def search_players(q: str, limit: int = 15) -> list[dict]:
    s = views().seasons
    hits = s[s["name"].str.contains(q, case=False, na=False)]
    g = (hits.sort_values("season_year").groupby("player_id")
             .agg(name=("name", "last"), team=("team_name", "last"), last_year=("season_year", "max"),
                  peak=("cis_pct", "max")).reset_index())
    return g.sort_values("peak", ascending=False).head(limit).round(1).to_dict("records")


def _np(o):
    if isinstance(o, dict):
        return {k: _np(x) for k, x in o.items()}
    if isinstance(o, list):
        return [_np(x) for x in o]
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, float) and np.isnan(o):
        return None
    return o
