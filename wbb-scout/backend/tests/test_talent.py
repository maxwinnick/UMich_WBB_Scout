"""Team-Neutral Talent: recovers a planted team boost and behaves at the sample-size limits."""

import numpy as np
import pandas as pd

from app.features import talent


def _league(beta=0.05, n_players=3000, n_teams=120, seed=1):
    rng = np.random.default_rng(seed)
    team_net = {f"t{i}": rng.normal(0, 25) for i in range(n_teams)}
    rows = []
    for p in range(n_players):
        tal = rng.normal(0, 3)
        team = f"t{rng.integers(n_teams)}"
        for yr in (2022, 2023):
            if yr == 2023 and rng.random() < 0.4:  # 40% transfer
                team = f"t{rng.integers(n_teams)}"
            poss = int(rng.integers(30, 600))
            net = team_net[team] + rng.normal(0, 3)
            imp = tal + beta * net + rng.normal(0, 25 / np.sqrt(poss))
            rows.append({"player_id": f"p{p}", "season_year": yr, "season_id": str(yr), "team_id": team,
                         "possessions": poss, "minutes": poss * 2.0, "impact": imp, "net_ppp": net, "true": tal})
    df = pd.DataFrame(rows)
    # team net is the same for all players on a team-season
    df["net_ppp"] = df.groupby(["team_id", "season_year"])["net_ppp"].transform("mean")
    return df


def test_fit_recovers_team_boost():
    df = talent.prepare(_league(beta=0.05), None)
    p = talent.fit(df)
    assert p["ok"]
    assert 0.03 < p["beta"] < 0.07
    assert p["k"] > 0


def test_tnt_beats_raw_impact_at_recovering_talent():
    df = talent.prepare(_league(beta=0.08), None)
    out = talent.apply(df, talent.fit(df))
    raw = out["impact"].corr(out["true"], method="spearman")
    tnt = out["tnt"].corr(out["true"], method="spearman")
    assert tnt > raw


def test_limits_reliability_and_prior():
    df = talent.prepare(_league(), None)
    p = talent.fit(df)
    big = df.head(3).assign(possessions=10_000_000)
    out = talent.apply(big, p)
    np.testing.assert_allclose(out["tnt"], out["impact"] - p["beta"] * out["net_c"], atol=1e-3)
    none = df.head(3).assign(impact=np.nan)
    out = talent.apply(none, p)
    np.testing.assert_allclose(out["tnt"], out["tnt_prior"])
    assert out["team_effect"].isna().all()


def test_same_numbers_better_program_higher_low_minute_tnt():
    """With real-data-like parameters (program prior stronger than the team boost), a low-minute player with the
    same impact on a much stronger team rates higher; a high-minute one is discounted for the team boost."""
    p = {"ok": True, "beta": 0.035, "k": 75.0, "prior_intercept": -3.4, "prior_net": 0.105, "prior_min_share": 6.2}
    two = pd.DataFrame({"impact": [1.0, 1.0], "possessions": [60, 60], "minutes": [120, 120], "net_c": [60.0, -10.0],
                        "min_share": [0.3, 0.3], "season_year": [2023, 2023]})
    out = talent.apply(two, p)
    assert out["tnt"].iloc[0] > out["tnt"].iloc[1]
    out = talent.apply(two.assign(possessions=5000), p)
    assert out["tnt"].iloc[0] < out["tnt"].iloc[1]


def test_not_enough_data():
    df = talent.prepare(_league(n_players=20), None)
    assert not talent.fit(df)["ok"]
    out = talent.apply(df, {"ok": False})
    assert out["tnt"].isna().all()
