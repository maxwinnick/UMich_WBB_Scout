import numpy as np
import pandas as pd

from app.features.success import expected_by_grade, expected_outcome


def test_grade_expectation_is_monotonic_and_ties_share_a_value():
    rng = np.random.default_rng(0)
    grade = pd.Series(rng.choice([88, 90, 91, 93, 95, 97], size=300).astype(float))
    outcome = pd.Series(10 + (grade - 85) * 5 + rng.normal(0, 15, 300))
    e = expected_by_grade(grade, outcome)
    by = pd.DataFrame({"g": grade, "e": e}).groupby("g")["e"]
    assert (by.nunique() == 1).all()                     # same grade -> same expectation
    assert by.first().is_monotonic_increasing            # higher grade never expects less


def test_grade_zero_is_missing():
    grade = pd.Series([0, 90, 91, 92, 93, 94, 95], dtype=float)
    outcome = pd.Series([50, 40, 45, 50, 55, 60, 65], dtype=float)
    assert np.isnan(expected_by_grade(grade, outcome).iloc[0])


def test_blend_weights():
    rank = pd.Series(range(1, 61), dtype=float)
    grade = pd.Series(np.repeat([97, 95, 93, 91], 15), dtype=float)
    outcome = pd.Series(np.linspace(95, 30, 60))
    g = expected_outcome(rank, grade, outcome, 1.0)
    r = expected_outcome(rank, grade, outcome, 0.0)
    h = expected_outcome(rank, grade, outcome, 0.5)
    assert np.allclose(g["expected_pct"], g["expected_grade"])
    assert np.allclose(r["expected_pct"], r["expected_rank"])
    assert np.allclose(h["expected_pct"], 0.5 * (h["expected_grade"] + h["expected_rank"]))


def test_tool_schema_from_hints_and_docstring():
    from app.tools import load_all

    t = load_all()["players_outside_espn_top100"]
    props = t.input_schema["properties"]
    assert props["status"]["enum"] == ["ESPN 101+", "Unlisted (US)", "International"]
    assert props["min_tier"]["default"] == "Starter"
    assert "power conference" in props["power_only"]["description"]
    assert t.input_schema["required"] == []
