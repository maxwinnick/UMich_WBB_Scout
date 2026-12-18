import numpy as np
import pandas as pd

from app.etl.ingest_intl import country_of, parse_competition
from app.intl_model import STATS, TranslationModel, loso, metrics, person_projection


def _synthetic(n_players=240, seed=0) -> pd.DataFrame:
    """FIBA youth rows whose D1 freshman percentile depends on pts/40 and on competition strength."""
    rng = np.random.default_rng(seed)
    comps = [("c_euA", "U18", "A", "Europe", 10.0), ("c_euB", "U18", "B", "Europe", -10.0),
             ("c_w17", "U17", "A", "World", 15.0), ("c_am", "U16", "A", "Americas", 0.0)]
    rows = []
    for i in range(n_players):
        skill = rng.normal(0, 1)
        first = int(rng.choice([2020, 2021, 2022, 2023, 2024]))
        for k in rng.choice(len(comps), size=2, replace=False):
            cid, tier, div, reg, eff = comps[k]
            pts40 = 15 + 5 * skill - eff / 4 + rng.normal(0, 2)
            rows.append({"career_id": f"p{i}", "comp_id": cid, "age_tier": tier, "division": div, "region": reg,
                         "country": "Spain", "minutes": 150.0, "season_year": first - 1, "first_cw_year": first,
                         "pts40": pts40, "reb40": 8 + rng.normal(0, 2), "ast40": 3 + rng.normal(0, 1),
                         "stl40": 2.0, "blk40": 0.5, "tov40": 3.0, "ts": 0.5, "usage": 0.2, "margin": 0.0,
                         "height_in": 72.0, "_skill": skill})
    df = pd.DataFrame(rows)
    df["fresh_pct"] = (50 + 20 * df.groupby("career_id")["_skill"].transform("first")).clip(0, 100)
    return df


def test_model_trains_and_scores_a_held_out_season():
    t = _synthetic()
    train, test = t[t["first_cw_year"] != 2024], t[t["first_cw_year"] == 2024]
    m = TranslationModel(alpha=3.0).fit(train, train["fresh_pct"])
    p = person_projection(test, m.predict(test))
    actual = test.drop_duplicates("career_id").set_index("career_id")["fresh_pct"].reindex(p.index)
    assert len(p) == test["career_id"].nunique()
    assert p.between(0, 100).all()
    assert np.corrcoef(p, actual)[0, 1] > 0.8
    assert (p - actual).abs().mean() < (actual - actual.mean()).abs().mean()  # beats predicting the mean


def test_leave_one_season_out_metrics():
    h = loso(_synthetic(), "fresh_pct", "ridge", 3.0)
    assert set(h["season"]) == {2020, 2021, 2022, 2023, 2024}
    m = metrics(h)
    assert m["mae"] < m["baseline_mae"]
    assert m["spearman"] > 0.7


def test_same_line_projects_higher_in_a_stronger_competition():
    t = _synthetic()
    m = TranslationModel(alpha=1.0).fit(t, t["fresh_pct"])
    line = {c: 15.0 if c == "pts40" else m.means[c] for c in STATS}
    strong = pd.DataFrame([{**line, "comp_id": "c_w17", "age_tier": "U17", "division": "A", "region": "World", "height_in": 72.0}])
    weak = pd.DataFrame([{**line, "comp_id": "c_euB", "age_tier": "U18", "division": "B", "region": "Europe", "height_in": 72.0}])
    assert m.predict(strong)[0] > m.predict(weak)[0]


def test_competition_parsing():
    assert parse_competition("FIBA Europe U18 - Division B ( W )") == {"age_tier": "U18", "division": "B", "region": "Europe", "youth": True}
    assert parse_competition("FIBA U19 World Championship ( W )")["region"] == "World"
    assert parse_competition("FIBA AmeriCup U18 ( W )")["region"] == "Americas"
    assert parse_competition("FIBA EuroBasket ( W )")["youth"] is False
    assert country_of("BrazilU17") == "Brazil" and country_of("Spain U18") == "Spain" and country_of(None) is None
