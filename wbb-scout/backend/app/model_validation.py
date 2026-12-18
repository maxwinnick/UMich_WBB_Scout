"""Does the model measure talent? Out-of-sample checks for CIS vs Team-Neutral Talent (TNT).

Each test compares candidate measures of a player-season on something they did not see:

  transfer   Talent measured at school A should predict how she plays at school B. This is the
             direct test of "talent independent of team". TNT is refit using only moves that
             started on or before `split` so the test moves are never used to fit it.
  stability  Same player, same team, season t vs t+1 (a talent measure should be stable).
  wnba       Career outcome (best-2 of first 4 seasons) vs reaching the WNBA (rank AUC).
  survey     Agreement with the staff survey consensus (see app/survey.py), next to the
             raters' own agreement, which is the ceiling any model can reach.

Run `wbb validate`; the Calibration page shows the last run.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd


def _sp(a, b) -> float | None:
    a, b = pd.Series(np.asarray(a, float)), pd.Series(np.asarray(b, float))
    m = a.notna() & b.notna()
    if m.sum() < 10 or a[m].nunique() < 2 or b[m].nunique() < 2:
        return None
    return round(float(a[m].rank().corr(b[m].rank())), 4)


def _auc(score, label) -> float | None:
    s, y = pd.Series(np.asarray(score, float)), pd.Series(np.asarray(label, bool))
    m = s.notna()
    s, y = s[m], y[m]
    if y.sum() < 3 or (~y).sum() < 3:
        return None
    r = s.rank()
    n1, n0 = y.sum(), (~y).sum()
    return round(float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)), 4)


def transfer_test(split: int = 2023) -> dict:
    from app.analytics import views
    from app.features import talent
    from app.features.success import DEFAULTS, apply_weights, cis_components

    v = views()
    comp = cis_components(v.raw_ps, v.raw_ts, DEFAULTS)
    df = talent.prepare(comp.drop(columns=["tnt", "tnt_pct", "team_effect", "tnt_reliability", "tnt_prior"],
                                  errors="ignore"), v.raw_ts)
    honest = talent.fit(df, train_through=split)
    df = talent.apply(df, honest)
    df["cis_pct"] = apply_weights(comp, DEFAULTS)["cis_pct"].to_numpy()
    pr = talent.move_pairs(df)
    pr = pr[pr["moved"] & (pr["season_year"] > split) & (pr["possessions_n"] >= 100)]
    key = df.set_index(["player_id", "season_year"])
    pre = key.reindex(list(zip(pr["player_id"], pr["season_year"])))
    post = key.reindex(list(zip(pr["player_id"], pr["season_year"] + 1)))
    neutral_post = post["impact"].to_numpy() - honest["beta"] * post["net_c"].to_numpy()
    low = (pre["possessions"] < 150).to_numpy()
    cands = {"CIS (current)": pre["cis_pct"], "Synergy impact": pre["impact"], "TNT": pre["tnt"]}
    rows = []
    for name, x in cands.items():
        x = np.asarray(x, float)
        rows.append({"measure": name,
                     "next_team_neutral": _sp(x, neutral_post),
                     "next_team_cis": _sp(x, post["cis_pct"]),
                     "low_minutes_next_neutral": _sp(x[low], neutral_post[low])})
    return {"split": split, "n": len(pr), "n_low_minutes": int(low.sum()), "rows": rows,
            "fit": {k: honest[k] for k in ("beta", "k", "prior_net", "prior_min_share", "n_moves")}}


def stability_test() -> dict:
    from app.analytics import views

    s = views().seasons
    s = s[s["possessions"].fillna(0) >= 100]
    nxt = s[["player_id", "season_year", "team_id", "cis_pct", "tnt_pct"]].copy()
    nxt["season_year"] -= 1
    pr = s.merge(nxt, on=["player_id", "season_year"], suffixes=("", "_n"))
    pr = pr[pr["team_id"] == pr["team_id_n"]]
    return {"n": len(pr), "rows": [
        {"measure": "CIS (current)", "next_season": _sp(pr["cis_pct"], pr["cis_pct_n"])},
        {"measure": "TNT", "next_season": _sp(pr["tnt_pct"], pr["tnt_pct_n"])}]}


def wnba_test() -> dict:
    from app.analytics import views
    from app.features.success import DEFAULTS, career_outcomes

    v = views()
    if not v.wnba:
        return {"n": 0, "rows": []}
    s = v.seasons
    # careers that started early enough to have had a WNBA shot
    first = s.groupby("player_id")["season_year"].min()
    ids = first[first <= s["season_year"].max() - 4].index
    ss = s[s["player_id"].isin(ids)]
    rows = []
    for name, col in [("CIS (current)", "cis_pct"), ("TNT", "tnt_pct")]:
        out = career_outcomes(ss.assign(outcome_score=ss[col]), DEFAULTS)
        rows.append({"measure": name, "wnba_auc": _auc(out, out.index.isin(v.wnba))})
    return {"n": len(ids), "n_wnba": int(pd.Index(ids).isin(v.wnba).sum()), "rows": rows}


def survey_test() -> dict:
    from app import survey

    try:
        return survey.agreement()
    except Exception as e:  # noqa: BLE001 - no survey yet
        return {"n": 0, "error": str(e)}


def run(save: bool = True) -> dict:
    out = {"transfer": transfer_test(), "stability": stability_test(), "wnba": wnba_test(), "survey": survey_test()}
    if save:
        from app.db import connect

        with connect() as con:
            con.execute("INSERT OR REPLACE INTO model_settings VALUES ('validation', ?, now())",
                        [json.dumps(out, default=float)])
    return out


def last() -> dict | None:
    from app.db import query_df

    try:
        row = query_df("SELECT value, updated_at FROM model_settings WHERE key = 'validation'")
    except Exception:  # noqa: BLE001
        return None
    if row.empty:
        return None
    return {**json.loads(row["value"].iloc[0]), "run_at": str(row["updated_at"].iloc[0])}
