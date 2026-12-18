"""Staff survey: CSV parse/validate, consensus, agreement statistics, export/import round trip."""

import numpy as np
import pandas as pd
import pytest

from app import survey


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setenv("WBB_DB_PATH", str(tmp_path / "t.duckdb"))
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def _csv(rows, header="survey_id,item_id,rater,player,rating_1_to_5,confidence_1_to_3,notes"):
    return "# rubric line\n# another\n" + header + "\n" + "\n".join(rows) + "\n"


def test_parse_skips_rubric_and_blanks():
    df, errors = survey.parse_csv(_csv(["S1,M01,Kim,A,4,3,good #1 scorer", "S1,M02,Kim,B,,,", "S1,M03,Kim,C,2,,"]))
    assert errors == []
    assert list(df["item_id"]) == ["M01", "M03"]
    assert df.loc[df["item_id"] == "M03", "confidence"].iloc[0] == 2.0  # blank -> 2
    assert df["notes"].iloc[0] == "good #1 scorer"  # '#' inside a note is kept


@pytest.mark.parametrize("bad", ["6", "0", "3.5", "x"])
def test_parse_rejects_bad_rating(bad):
    _, errors = survey.parse_csv(_csv([f"S1,M01,Kim,A,{bad},,"]))
    assert errors and "M01" in errors[0]


def test_parse_missing_column():
    _, errors = survey.parse_csv("item_id,player\nM01,A\n")
    assert "rating_1_to_5" in errors[0]


def test_consensus_normalises_harsh_rater():
    items = [f"M{i:02d}" for i in range(10)]
    truth = np.arange(10)
    rows = []
    for i, t in zip(items, truth):
        rows.append({"item_id": i, "rater": "gen", "rating": min(5, 2 + t // 3), "confidence": 2})
        rows.append({"item_id": i, "rater": "harsh", "rating": 1 + t // 3, "confidence": 2})
    c = survey.consensus(pd.DataFrame(rows)).set_index("item_id")
    assert c.loc[items, "consensus"].is_monotonic_increasing


def test_icc_and_alpha_perfect_agreement():
    m = np.array([[1, 1, 1], [3, 3, 3], [5, 5, 5], [2, 2, 2]], float)
    assert survey.icc(m)["icc_average"] == pytest.approx(1.0)
    r = pd.DataFrame([{"item_id": i, "rater": f"r{j}", "rating": m[i, j]} for i in range(4) for j in range(3)])
    assert survey.kripp_alpha_interval(r) == pytest.approx(1.0)


def test_icc_noise_is_low():
    rng = np.random.default_rng(0)
    m = rng.integers(1, 6, size=(40, 3)).astype(float)
    assert survey.icc(m)["icc_average"] < 0.4


def test_fit_tiers_recovers_bands():
    score = np.linspace(0, 100, 101)
    cons = np.select([score >= 90, score >= 70, score >= 40], [5, 4, 3], 1).astype(float)
    t = survey.fit_tiers(score, cons)
    assert t["tier_accuracy"] > 0.95
    assert abs(t["tier_rotation"] - 40) <= 5 and abs(t["tier_starter"] - 70) <= 5 and abs(t["tier_star"] - 90) <= 3


def _seasons():
    rows = []
    for i in range(30):
        rows.append({"player_id": f"p{i}", "season_year": 2020 + i % 6, "team_id": survey.MICHIGAN, "team_name": "Michigan",
                     "name": f"Player {i}", "possessions": 150 + i, "games": 30, "minutes": 600.0, "points": 300,
                     "off_reb": 30, "def_reb": 60, "assists": 40, "tnt_pct": float(i * 3), "cis_pct": float(i * 3), "tnt": i / 10,
                     "team_effect": 0.5, "height_in": 72})
    for i in range(5):  # same players at another school
        rows.append({**rows[i], "team_id": "other", "team_name": "Other U", "season_year": 2019})
    return pd.DataFrame(rows)


def test_build_export_import_roundtrip(tmp_db):
    s = _seasons()
    out = survey.build_sample(n=20, cross=3, seed=1, seasons=s)
    sid = out["survey_id"]
    assert len(out["items"]) == 23
    assert sum(1 for r in out["items"] if r["kind"] == "cross_team") == 3
    files = {}
    for rater, shift in [("Kim", 0), ("Lee", 1)]:
        text = survey.export_csv(sid, rater, seasons=s)
        assert "cis_pct" not in text and "tnt" not in text.lower().split("\n# ")[-1]  # no model scores
        df = pd.read_csv(pd.io.common.StringIO("\n".join(ln for ln in text.splitlines() if not ln.startswith("#"))), dtype=str)
        df["rating_1_to_5"] = [str(min(5, 1 + (int(i[1:]) % 5) + shift)) for i in df["item_id"]]
        files[f"{rater}.csv"] = "\n".join(f"# {x}" for x in survey.RUBRIC) + "\n" + df.to_csv(index=False)
    files["bad.csv"] = _csv([f"{sid},M01,Bad,A,9,,"])
    rep = survey.import_texts(files)
    assert rep["imported"] == 46
    bad = next(f for f in rep["files"] if f["file"] == "bad.csv")
    assert bad["errors"]
    a = survey.agreement(sid, seasons=s)
    assert a["n"] == 23 and a["raters"] == ["Kim", "Lee"]
    assert a["icc"]["n_raters"] == 2
    # re-import replaces rather than duplicates
    assert survey.import_texts({"Kim.csv": files["Kim.csv"]})["imported"] == 23
    assert len(survey.ratings(sid)) == 46


def test_unknown_item_rejected(tmp_db):
    s = _seasons()
    sid = survey.build_sample(n=10, cross=0, seed=1, seasons=s)["survey_id"]
    rep = survey.import_texts({"x.csv": _csv([f"{sid},ZZ99,Kim,A,3,,"])})
    assert rep["imported"] == 0 and "ZZ99" in rep["files"][0]["errors"][0]
