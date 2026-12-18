import pandas as pd

from app.rosters_link import career_aliases, link_rows, norm_name


def syn_frame(rows):
    df = pd.DataFrame(rows, columns=["player_id", "season_year", "name", "team_id", "team_name", "games", "minutes", "person_id"])
    df["n"] = df["name"].map(norm_name)
    return df


SYN = syn_frame([
    ("a1", 2026, "Maddie  Nolan", "A", "Alpha Eagles", 30, 900, "P1"),
    ("a2", 2025, "Rae Shirt", "A", "Alpha Eagles", 20, 300, "P2"),          # no 2026 box score (redshirt)
    ("b1", 2026, "Tia Mover", "B", "Beta State Bears", 31, 800, "P3"),       # transfers to A for 2027
    ("c1", 2026, "Chazadi Wright", "C", "Gamma Tech", 28, 500, "P4"),
    ("b2", 2025, "Kim Split", "B", "Beta State Bears", 29, 700, "P5"),       # Synergy issued a new career at A
    ("a3", 2026, "Kim Split", "A", "Alpha Eagles", 25, 600, "P6"),
])


def test_link_passes():
    rows = pd.DataFrame([
        {"team_id": "A", "season_year": 2026, "name": "Maddie Nolan", "previous_school": None},
        {"team_id": "A", "season_year": 2026, "name": "Rae Shirt", "previous_school": None},
        {"team_id": "A", "season_year": 2026, "name": "Walk On", "previous_school": None},
        {"team_id": "A", "season_year": 2027, "name": "Tia Mover", "previous_school": "Beta State"},
        {"team_id": "D", "season_year": 2027, "name": "Chazadi 'Chit-Chat' Wright", "previous_school": "Gamma Tech"},
    ])
    out = link_rows(rows, SYN).set_index("name")
    assert out.loc["Maddie Nolan", "person_id"] == "P1"
    assert out.loc["Rae Shirt", "person_id"] == "P2"          # same team, other season
    assert out.loc["Walk On", "person_id"] is None
    assert out.loc["Tia Mover", "person_id"] == "P3"          # last season's player at her previous school
    assert out.loc["Chazadi 'Chit-Chat' Wright", "person_id"] == "P4"


def test_career_alias_from_previous_school():
    rows = link_rows(pd.DataFrame([{"team_id": "A", "season_year": 2026, "name": "Kim Split", "previous_school": "Beta State"}]), SYN)
    al = career_aliases(rows, SYN)
    assert al[["alias_id", "person_id"]].values.tolist() == [["P5", "P6"]]
