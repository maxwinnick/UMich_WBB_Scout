"""Defining "success" — the outcome variable every model is trained against.

The meeting's core point: raw points mislead. A 5-ppg starter on a top-10 team
can be worth more than an 18-ppg scorer on a bad team. So the season-level
metric blends *value* (Synergy wins added, impact) with *context* (how good
the team was and how much the player was trusted on it).

    CIS (Contextual Impact Score), per player-season
        = 0.55 * z(wins_added)              counting value: role x quality
        + 0.25 * z(synergy impact)          rate value
        + 0.20 * z(team net PPP) * min_share  "played real minutes for a good team"

    CIS is raw *output*. Team-Neutral Talent (features/talent.py) removes the team: it is the
    default basis for recruit/career outcomes because it better predicts how a player does on a
    new team (`wbb validate`). Setting `outcome_basis_tnt` = 0 switches back to CIS.

Weights are a starting point to tune with Sean — they're in WEIGHTS so the UI
can expose them later.

Two separate outcome definitions (per the meeting):
  * HS recruits:   mean of best two CIS seasons within first four years -> percentile
  * Portal players: first post-transfer CIS vs. last pre-transfer CIS (1-2 yr window)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Every tunable knob lives here; the Calibration page edits these (saved in model_settings).
DEFAULTS: dict[str, float] = {
    "w_wins": 0.55,        # Synergy wins added (counting value: role x quality)
    "w_impact": 0.25,      # Synergy player impact (rate value)
    "w_context": 0.20,     # team net rating x share of minutes ("trusted on a good team")
    "w_defense": 0.0,      # Synergy defensive impact (extra credit for defenders, e.g. rim-protecting bigs)
    "min_possessions": 100,
    "best_n": 2,           # outcome = mean of best N seasons ...
    "window": 4,           # ... within the first M college seasons
    "tier_star": 90, "tier_starter": 70, "tier_rotation": 40,
    "fit_need_weight": 0.65,  # portal fit: share of score from team needs (rest = overall impact)
    # Expected outcome for a recruit: 1.0 = from ESPN grade only, 0.0 = from ESPN rank only, between = blend.
    # Grade is the default because rank spacing isn't uniform (#8 vs #9 ≠ #48 vs #49) and ESPN's own
    # grade bands encode those uneven gaps (and grades exist for every class; ranks don't for 2023+).
    "basis_grade_weight": 1.0,
    # Team-Neutral Talent (features/talent.py). -1 = fit from transfers (recommended).
    "w_talent": 0.0,       # optional TNT term inside CIS (survey fitting can turn it on)
    "tnt_beta": -1.0,      # impact points of team boost per point of team net rating
    "tnt_k": -1.0,         # possessions before a player's own numbers outweigh the program prior
    # What recruit / career outcomes are measured on: 0 = CIS (raw output), 1 = TNT (talent with team removed).
    # TNT is the default because it predicts a player's next team better (see `wbb validate`).
    "outcome_basis_tnt": 1.0,
}


def active_settings() -> dict:
    """Saved settings from the Calibration page, falling back to DEFAULTS."""
    import json

    from app.db import query_df

    try:
        row = query_df("SELECT value FROM model_settings WHERE key = 'active'")
        saved = json.loads(row["value"].iloc[0]) if not row.empty else {}
    except Exception:  # noqa: BLE001 - table may not exist yet
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def _z(s: pd.Series) -> pd.Series:
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd and not np.isnan(sd) else s * 0


def tier(pct: float | None, st: dict | None = None) -> str:
    st = st or DEFAULTS
    if pct is None or pd.isna(pct):
        return "No D1 record"
    if pct >= st["tier_star"]:
        return "Star"
    if pct >= st["tier_starter"]:
        return "Starter"
    if pct >= st["tier_rotation"]:
        return "Rotation"
    return "Reserve"


def cis_components(ps: pd.DataFrame, team_seasons: pd.DataFrame, st: dict | None = None,
                   talent_params: dict | None = None) -> pd.DataFrame:
    """Per player-season z-scores (within season) that CIS is a weighted sum of, plus TNT columns.

    The fitted talent parameters are left in `df.attrs["talent"]`.
    """
    from app.features import talent

    df = ps.merge(team_seasons[["team_id", "season_id", "net_ppp"]], on=["team_id", "season_id"], how="left")
    team_minutes = df.groupby(["team_id", "season_id"])["minutes"].transform("sum").replace(0, np.nan)
    df["min_share"] = (df["minutes"] / team_minutes * 5).clip(0, 1).fillna(0)   # 1.0 == played every minute
    df = talent.prepare(df, team_seasons)
    params = talent_params if talent_params is not None else talent.fit(df, st=st)
    df = talent.apply(df, params, min_poss=int((st or DEFAULTS).get("min_possessions", 100)))
    df["net_ppp"] = df["net_ppp"].fillna(0)
    g = df.groupby("season_id")
    zs = lambda c: g[c].transform(lambda x: _z(x.fillna(0)))
    df["z_wins"] = zs("wins_added")
    df["z_impact"] = zs("impact")
    df["z_def"] = zs("def_impact") if "def_impact" in df else 0.0
    df["z_ctx"] = zs("net_ppp") * df["min_share"]
    df["z_tnt"] = zs("tnt") if "tnt" in df else 0.0
    df.attrs["talent"] = params
    return df


def apply_weights(comp: pd.DataFrame, st: dict) -> pd.DataFrame:
    df = comp.copy()
    df["cis"] = (st["w_wins"] * df["z_wins"] + st["w_impact"] * df["z_impact"]
                 + st["w_context"] * df["z_ctx"] + st["w_defense"] * df["z_def"]
                 + st.get("w_talent", 0.0) * df.get("z_tnt", 0.0))
    qualified = df["possessions"].fillna(0) >= st["min_possessions"]
    # qualified players spread over 0-100; low-volume players are ranked among themselves into 0-25
    # (clipping them to one value would tie hundreds of players at the same percentile)
    df["cis_pct"] = np.nan
    df.loc[qualified, "cis_pct"] = df[qualified].groupby("season_id")["cis"].rank(pct=True) * 100
    df.loc[~qualified, "cis_pct"] = df[~qualified].groupby("season_id")["cis"].rank(pct=True) * 25
    df["outcome_score"] = df[outcome_col(st)] if outcome_col(st) in df else df["cis_pct"]
    return df


def outcome_col(st: dict | None) -> str:
    """Which season percentile recruit/career outcomes are built from."""
    return "tnt_pct" if (st or DEFAULTS).get("outcome_basis_tnt", 0) >= 0.5 else "cis_pct"


def season_cis(ps: pd.DataFrame, team_seasons: pd.DataFrame, st: dict | None = None) -> pd.DataFrame:
    """Add `cis`, `cis_pct`, TNT columns and `outcome_score` to a player-season frame."""
    st = st or DEFAULTS
    comp = cis_components(ps, team_seasons, st)
    out = apply_weights(comp, st)
    out.attrs["talent"] = comp.attrs.get("talent", {})
    return out


def recruit_outcomes(seasons: pd.DataFrame, class_year_by_player: pd.Series, st: dict | None = None) -> pd.DataFrame:
    """Career outcome for HS recruits: mean of best N CIS percentiles within the first M seasons."""
    st = st or DEFAULTS
    n, m = int(st["best_n"]), int(st["window"])
    df = seasons.merge(class_year_by_player.rename("class_year"), left_on="player_id", right_index=True)
    df = df[(df["season_year"] > df["class_year"]) & (df["season_year"] <= df["class_year"] + m)]
    col = "outcome_score" if "outcome_score" in df else "cis_pct"
    best = (df.sort_values(col, ascending=False).groupby("player_id").head(n)
              .groupby("player_id")[col].mean().rename("outcome_pct"))
    peak = df.groupby("player_id")[col].max().rename("peak_pct")
    out = pd.concat([best, peak], axis=1)
    out["tier"] = out["outcome_pct"].map(lambda p: tier(p, st))
    return out


def career_outcomes(seasons: pd.DataFrame, st: dict | None = None) -> pd.Series:
    """Outcome for any player (recruit or not): best N of her first M seasons in our data."""
    st = st or DEFAULTS
    n, m = int(st["best_n"]), int(st["window"])
    s = seasons.sort_values("season_year")
    s = s[s.groupby("player_id").cumcount() < m]
    col = "outcome_score" if "outcome_score" in s else "cis_pct"
    return (s.sort_values(col, ascending=False).groupby("player_id").head(n)
              .groupby("player_id")[col].mean())


def expected_by_grade(grade: pd.Series, outcome: pd.Series) -> pd.Series:
    """Expected outcome given ESPN grade (isotonic: a higher grade never predicts a worse outcome).

    Players with the same grade share one expectation, which is what ESPN's grade says: ties are ties.
    Grades <= 0 are treated as missing.
    """
    from sklearn.isotonic import IsotonicRegression

    g = grade.where(grade > 0)
    mask = g.notna() & outcome.notna()
    if mask.sum() < 5 or g[mask].nunique() < 2:
        return pd.Series(np.nan, index=grade.index)
    iso = IsotonicRegression(increasing=True, out_of_bounds="clip")
    iso.fit(g[mask].astype(float), outcome[mask])
    exp = pd.Series(np.nan, index=grade.index)
    exp[g.notna()] = iso.predict(g[g.notna()].astype(float))
    return exp


def expected_outcome(rank: pd.Series, grade: pd.Series, outcome: pd.Series, w_grade: float) -> pd.DataFrame:
    """Expected outcome by rank, by grade, and the blend used for value-over-expectation."""
    er = expected_by_rank(rank, outcome)
    eg = expected_by_grade(grade, outcome)
    blend = (w_grade * eg + (1 - w_grade) * er).where(eg.notna() & er.notna(), eg.fillna(er) if w_grade >= 0.5 else er.fillna(eg))
    return pd.DataFrame({"expected_rank": er, "expected_grade": eg, "expected_pct": blend})


def expected_by_rank(rank: pd.Series, outcome: pd.Series) -> pd.Series:
    """Expected outcome given ESPN rank (isotonic: better rank never predicts worse).

    The residual (actual - expected) is the 'value over rank' signal — positive
    means ESPN under-ranked the player.
    """
    from sklearn.isotonic import IsotonicRegression

    mask = rank.notna() & outcome.notna()
    if mask.sum() < 5:
        return pd.Series(np.nan, index=rank.index)
    iso = IsotonicRegression(increasing=False, out_of_bounds="clip")
    iso.fit(np.log(rank[mask]), outcome[mask])
    exp = pd.Series(np.nan, index=rank.index)
    exp[rank.notna()] = iso.predict(np.log(rank[rank.notna()]))
    return exp


def transfer_translation(seasons: pd.DataFrame, transfers: pd.DataFrame) -> pd.DataFrame:
    """Pre (last season before cycle) vs post (first season after) for each portal move."""
    s = seasons.set_index(["player_id", "season_year"])
    rows = []
    for t in transfers.dropna(subset=["synergy_player_id"]).itertuples():
        pid, yr = t.synergy_player_id, t.cycle_year
        pre = s.loc[(pid, yr)] if (pid, yr) in s.index else None
        post = s.loc[(pid, yr + 1)] if (pid, yr + 1) in s.index else None
        if pre is None:
            continue
        rows.append({
            "player_id": pid, "name": t.name, "cycle_year": yr, "from_team": t.from_team, "to_team": t.to_team,
            "from_conference": t.from_conference, "to_conference": t.to_conference,
            "role": pre.get("offensive_role"), "height_in": t.height_in,
            "pre_ppp": pre.get("ppp"), "pre_usage": pre.get("usage_proxy"), "pre_cis_pct": pre.get("cis_pct"),
            "pre_tnt_pct": pre.get("tnt_pct"),
            "post_ppp": None if post is None else post.get("ppp"),
            "post_cis_pct": None if post is None else post.get("cis_pct"),
            "post_tnt_pct": None if post is None else post.get("tnt_pct"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["delta_ppp"] = df["post_ppp"] - df["pre_ppp"]
        df["delta_cis_pct"] = df["post_cis_pct"] - df["pre_cis_pct"]
    return df
