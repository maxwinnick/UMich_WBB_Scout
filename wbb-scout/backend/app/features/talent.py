"""Team-Neutral Talent (TNT): how good a player is, with the team taken out.

Why: Synergy's impact rating is an on-court, team-relative number. It correlates 0.64 with team net
rating, so a player on UConn looks better than the same player on FAU. But being on UConn is also
*evidence* of talent (UConn recruits and plays better players). TNT separates the two effects,
empirically, from the ~2,700 players who changed teams between seasons:

  1. Team boost  (beta)   How much a player's impact rises per point of team net rating.
                          Measured on transfers: hold a player's prior impact fixed, and see how
                          her next-season impact moves with the destination team's net rating
                          *the season before she arrived* (using the same-season net would credit
                          the team for her own contribution and roughly double beta).
  2. Prior        (gamma) What we expect of a player before seeing her numbers, given the program
                          and how much the coach trusted her (minutes share). A UConn bench player
                          earned her spot on a 69-net team; an FAU bench player on a -10 team.
  3. Shrinkage    (k)     How many possessions it takes before her own numbers outweigh the prior.
                          Chosen to best predict transfers' next-season, team-neutral impact.

    tnt = r * (impact - beta * net_c)  +  (1 - r) * prior(net_c, min_share)
    r   = possessions / (possessions + k)

This is the empirical-Bayes structure used by public college models (Bart Torvik's transfer
translations, BPM-style team adjustments, RAPM priors). Every coefficient is fit from data and
reported on the Calibration page; settings `tnt_beta` / `tnt_k` override them (-1 = fit).

Outputs per player-season:
    tnt            impact on an average D1 team, in Synergy impact points
    tnt_pct        percentile of tnt against that season's regular (100+ possession) players; low-minute
                   players are placed on the same scale (the shrinkage handles their small samples)
    team_effect    impact - tnt: how much the team inflated (+) or hid (-) her numbers
    tnt_reliability r above: 0 = all prior, 1 = all her own numbers
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_PAIR_POSS = 40      # both seasons of a move need this many possessions to count
K_GRID = (10, 25, 50, 75, 100, 150, 200, 300, 500, 800)


def _wls(y: np.ndarray, X: np.ndarray, w: np.ndarray) -> np.ndarray:
    X = np.column_stack([np.ones(len(X)), X])
    sw = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
    return b


def _wcorr(a: np.ndarray, b: np.ndarray, w: np.ndarray) -> float:
    am, bm = np.average(a, weights=w), np.average(b, weights=w)
    cov = np.average((a - am) * (b - bm), weights=w)
    return float(cov / np.sqrt(np.average((a - am) ** 2, weights=w) * np.average((b - bm) ** 2, weights=w)))


def prepare(ps: pd.DataFrame, team_seasons: pd.DataFrame) -> pd.DataFrame:
    """Season-centred team net rating and minutes share for every player-season."""
    df = ps.copy()
    if "net_ppp" not in df:
        df = df.merge(team_seasons[["team_id", "season_id", "net_ppp"]], on=["team_id", "season_id"], how="left")
    season_mean = df.groupby("season_year")["net_ppp"].transform("mean")
    df["net_c"] = (df["net_ppp"] - season_mean).fillna(0)
    if "min_share" not in df:
        tm = df.groupby(["team_id", "season_id"])["minutes"].transform("sum").replace(0, np.nan)
        df["min_share"] = (df["minutes"] / tm * 5).clip(0, 1).fillna(0)
    return df


def move_pairs(df: pd.DataFrame, min_poss: int = MIN_PAIR_POSS) -> pd.DataFrame:
    """Consecutive seasons of the same player; `moved` = she changed teams."""
    q = df[(df["possessions"].fillna(0) >= min_poss) & df["impact"].notna()]
    cols = ["player_id", "season_year", "team_id", "impact", "net_c", "possessions", "min_share"]
    nxt = q[cols].copy()
    nxt["season_year"] -= 1
    pr = q[cols].merge(nxt, on=["player_id", "season_year"], suffixes=("", "_n"))
    pr["moved"] = pr["team_id"] != pr["team_id_n"]
    # destination team's strength the season *before* she arrived (not influenced by her)
    tn = df.drop_duplicates(["team_id", "season_year"]).set_index(["team_id", "season_year"])["net_c"]
    pr["dest_prev_net"] = tn.reindex(list(zip(pr["team_id_n"], pr["season_year"]))).to_numpy()
    return pr


def fit(ps: pd.DataFrame, team_seasons: pd.DataFrame | None = None, st: dict | None = None,
        train_through: int | None = None) -> dict:
    """Fit beta, the prior and k. `train_through` limits fitting to moves starting in or before that
    season (for honest out-of-sample validation)."""
    st = st or {}
    df = prepare(ps, team_seasons) if "net_c" not in ps else ps
    out: dict = {"ok": False}
    if "impact" not in df or df["impact"].notna().sum() < 200:
        return {**out, "reason": "Not enough Synergy impact data to fit."}
    pr = move_pairs(df)
    if train_through is not None:
        pr = pr[pr["season_year"] <= train_through]
    mv = pr[pr["moved"] & pr["dest_prev_net"].notna()]
    if len(mv) < 100:
        return {**out, "reason": f"Only {len(mv)} team changes with impact on both sides; need 100."}
    w = np.minimum(mv["possessions"], mv["possessions_n"]).to_numpy(float)

    # 1. team boost: destination's pre-arrival net rating, controlling for her prior impact and prior team
    b = _wls(mv["impact_n"].to_numpy(float), mv[["impact", "net_c", "dest_prev_net"]].to_numpy(float), w)
    beta = float(b[3])
    if st.get("tnt_beta", -1) is not None and st.get("tnt_beta", -1) >= 0:
        beta = float(st["tnt_beta"])

    # 2. prior: team-neutral impact expected from program strength and minutes share
    base = df[(df["possessions"].fillna(0) >= 100) & df["impact"].notna()]
    if train_through is not None:
        base = base[base["season_year"] <= train_through]
    y = (base["impact"] - beta * base["net_c"]).to_numpy(float)
    pw = base["possessions"].to_numpy(float)
    pb = _wls(y, base[["net_c", "min_share"]].to_numpy(float), pw)

    # 3. shrinkage: the k whose TNT best predicts movers' next-season, team-neutral impact
    target = (mv["impact_n"] - beta * mv["net_c_n"]).to_numpy(float)
    raw = (mv["impact"] - beta * mv["net_c"]).to_numpy(float)
    prior = pb[0] + pb[1] * mv["net_c"].to_numpy(float) + pb[2] * mv["min_share"].to_numpy(float)
    poss = mv["possessions"].to_numpy(float)
    scores = {}
    for k in K_GRID:
        r = poss / (poss + k)
        scores[k] = _wcorr(r * raw + (1 - r) * prior, target, w)
    k = max(scores, key=scores.get)
    if st.get("tnt_k", -1) is not None and st.get("tnt_k", -1) > 0:
        k = float(st["tnt_k"])

    # diagnostics for the Calibration page
    naive = _wcorr(mv["impact"].to_numpy(float), target, w)
    return {
        "ok": True, "beta": beta, "beta_raw_fit": float(b[3]), "pre_team_coef": float(b[2]),
        "carryover": float(b[1]), "prior_intercept": float(pb[0]), "prior_net": float(pb[1]),
        "prior_min_share": float(pb[2]), "k": float(k), "k_scores": {str(kk): round(v, 4) for kk, v in scores.items()},
        "n_moves": len(mv), "n_prior": len(base),
        "corr_tnt": round(_wcorr((poss / (poss + k)) * raw + (1 - poss / (poss + k)) * prior, target, w), 4),
        "corr_raw_impact": round(naive, 4),
    }


def apply(df: pd.DataFrame, params: dict, min_poss: int = 100) -> pd.DataFrame:
    """Add tnt / tnt_pct / team_effect / tnt_reliability / tnt_prior to a prepared frame."""
    out = df.copy()
    if not params.get("ok"):
        for c in ("tnt", "tnt_pct", "team_effect", "tnt_reliability", "tnt_prior"):
            out[c] = np.nan
        return out
    beta, k = params["beta"], params["k"]
    prior = params["prior_intercept"] + params["prior_net"] * out["net_c"] + params["prior_min_share"] * out["min_share"]
    poss = out["possessions"].fillna(0).astype(float)
    has = out["impact"].notna()
    r = (poss / (poss + k)).where(has, 0.0)
    own = (out["impact"] - beta * out["net_c"]).fillna(0)
    out["tnt_prior"] = prior
    out["tnt_reliability"] = r
    out["tnt"] = r * own + (1 - r) * prior
    out["team_effect"] = (out["impact"] - out["tnt"]).where(has)
    # percentile against that season's regular players (same pool CIS ranks on), so a bench player is
    # placed by where her shrunk talent falls among rotation players rather than among walk-ons
    played = out["minutes"].fillna(0) > 0
    regular = played & (poss >= min_poss)
    out["tnt_pct"] = np.nan
    for _, g in out[played].groupby("season_year"):
        ref = np.sort(out.loc[g.index.intersection(out.index[regular]), "tnt"].to_numpy())
        if len(ref) == 0:
            continue
        lo = np.searchsorted(ref, g["tnt"].to_numpy(), side="left")
        hi = np.searchsorted(ref, g["tnt"].to_numpy(), side="right")
        out.loc[g.index, "tnt_pct"] = (lo + hi) / 2 / len(ref) * 100
    return out


def project_to_team(tnt: float, team_net_c: float, params: dict) -> float | None:
    """Expected Synergy impact for a player of talent `tnt` on a team of centred net rating."""
    if not params.get("ok") or tnt is None or pd.isna(tnt):
        return None
    return float(tnt + params["beta"] * team_net_c)
