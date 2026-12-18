"""Staff ratings: a coach rates the players she coached at any school, and only those."""

import pandas as pd
import pytest

from app import staff_calibration as sc
from app.config import get_settings

MICH, PSU = "mich", "psu"


@pytest.fixture
def staff_db(tmp_path, monkeypatch):
    from app.db import connect

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "t.duckdb"))
    monkeypatch.setattr(get_settings(), "wbb_home_team_id", MICH, raising=False)
    seasons = pd.DataFrame([
        # player, name, team, team name, season, poss, games, minutes, points, oreb, dreb, ast, cis, tnt
        ("p1", "Ava Stone", MICH, "Michigan Wolverines", 2027, 400, 10, 300, 180, 10, 40, 30, 90.0, 88.0),
        ("p2", "Mia Lee", MICH, "Michigan Wolverines", 2027, 300, 10, 250, 90, 5, 20, 10, 40.0, 45.0),
        ("p3", "Kai Jones", PSU, "Penn State Lady Lions", 2025, 500, 28, 800, 400, 20, 90, 60, 75.0, 70.0),
        ("p4", "Bench Player", PSU, "Penn State Lady Lions", 2025, 40, 6, 30, 8, 0, 3, 1, 10.0, 12.0),   # too few possessions
        ("p5", "Other School", "osu", "Ohio State Buckeyes", 2025, 500, 30, 900, 500, 20, 90, 60, 95.0, 93.0),
    ], columns=["player_id", "name", "team_id", "team_name", "season_year", "possessions", "games", "minutes", "points",
                "off_reb", "def_reb", "assists", "cis_pct", "tnt_pct"])
    seasons["off_impact"], seasons["def_impact"] = seasons["cis_pct"] / 10, seasons["tnt_pct"] / 20
    monkeypatch.setattr(sc, "_seasons", lambda: seasons)
    with connect() as con:
        con.execute("INSERT INTO syn_teams (team_id, name, full_name, conference) VALUES ('mich', 'Michigan', 'Michigan Wolverines', 'Big Ten')")
        con.execute("INSERT INTO coaches (coach_id, name) VALUES ('c-a', 'Coach A'), ('c-b', 'Coach B')")
        con.execute("""INSERT INTO staff_resolved (team_id, season_year, name, coach_id, title, title_norm, sort_order) VALUES
            ('mich', 2027, 'Coach A', 'c-a', 'Assistant Coach', 'AC', 1), ('mich', 2027, 'Coach B', 'c-b', 'Head Coach', 'HC', 0),
            ('psu', 2025, 'Coach A', 'c-a', 'Assistant Coach', 'AC', 2)""")
    return tmp_path


def test_a_ballot_covers_every_school_she_coached_at_and_nothing_else(staff_db):
    assert sc.home_team()["short_name"] == "Michigan"
    who = {c["coach_id"]: c for c in sc.staff()}
    assert who["c-a"]["ballot"] == 3 and who["c-a"]["schools"] == 2      # two at Michigan, one at Penn State
    assert who["c-b"]["ballot"] == 2 and who["c-b"]["schools"] == 1
    items = sc.ballot("c-a")["items"]
    assert [(i["name"], i["team_name"]) for i in items] == [
        ("Ava Stone", "Michigan Wolverines"), ("Mia Lee", "Michigan Wolverines"), ("Kai Jones", "Penn State Lady Lions")]
    assert items[2]["ppg"] == 14.3 and "cis_pct" not in items[0]          # box context only: nothing from the model


def test_rating_saves_clears_and_refuses_players_she_never_coached(staff_db):
    assert sc.rate("c-a", "p3", 2025, PSU, rating=4, confidence=3)["saved"] is True
    assert sc.ballot("c-a")["items"][2]["rating"] == 4
    assert {c["coach_id"]: c["rated"] for c in sc.staff()}["c-a"] == 1
    # each answer is saved on its own: the others are left as they were
    sc.rate("c-a", "p3", 2025, PSU, offense=5, notes="  elite shooter  ")
    sc.rate("c-a", "p3", 2025, PSU, rating=None)
    it = sc.ballot("c-a")["items"][2]
    assert pd.isna(it["rating"]) and (it["offense"], it["confidence"], it["notes"]) == (5, 3, "elite shooter")
    # "how well I know her" can be set before any score, and does not count as a rating
    sc.rate("c-a", "p1", 2027, MICH, confidence=1)
    assert sc.ballot("c-a")["items"][0]["confidence"] == 1 and sc.results()["n_ratings"] == 0
    sc.rate("c-a", "p1", 2027, MICH, confidence=None)                      # nothing left in the row: it is removed
    assert pd.isna(sc.ballot("c-a")["items"][0]["confidence"])
    for bad in [("c-b", "p3", 2025, PSU, {"rating": 4}), ("c-a", "p5", 2025, "osu", {"rating": 4}),
                ("c-a", "p1", 2027, MICH, {"rating": 6}), ("c-a", "p1", 2027, MICH, {"defense": 0}),
                ("c-a", "p1", 2027, MICH, {"hustle": 3})]:
        with pytest.raises(ValueError):
            sc.rate(*bad[:4], **bad[4])


def test_results_combine_coaches_and_flag_disagreement_with_the_model(staff_db):
    assert sc.results()["n_ratings"] == 0
    sc.rate("c-a", "p1", 2027, MICH, rating=5, talent=5)
    sc.rate("c-b", "p1", 2027, MICH, rating=4)
    sc.rate("c-a", "p2", 2027, MICH, rating=5, talent=2)      # the model has her at the 40th percentile
    sc.rate("c-a", "p3", 2025, PSU, rating=3, talent=4)
    r = sc.results()
    assert (r["n_ratings"], r["n_items"], r["n_shared"]) == (4, 3, 1)
    assert {x["name"]: x["n"] for x in r["raters"]} == {"Coach A": 3, "Coach B": 1}
    assert r["raters"][0]["vs_output"] is None                           # too few ratings to score one coach
    top = r["disagreements"][0]
    assert top["name"] == "Mia Lee" and top["gap"] > 1 and top["model_pct"] == 40
    assert r["by_score"]["talent"]["n"] == 3 and r["by_score"]["offense"]["n"] == 0 and r["by_score"]["rating"]["n"] == 3


def test_playbooks_are_in_the_system_prompt_for_the_home_program(staff_db):
    from app import assistant

    p = assistant.system_prompt()
    for heading in ("Playbook: scout a player", "Playbook: break down a team", "Playbook: evaluate a coach", "When to search the web"):
        assert heading in p
    assert "Michigan women's basketball staff" in p and "{home}" not in p


def test_saving_while_other_requests_are_reading_waits_instead_of_failing(staff_db):
    """The page saves a rating while its own refreshes are still reading; DuckDB refuses to mix the two in one process."""
    import threading
    import time

    from app.db import query_df

    stop, errors = threading.Event(), []

    def read():
        while not stop.is_set():
            try:
                query_df("SELECT count(*) FROM staff_ratings")
            except Exception as e:  # noqa: BLE001
                errors.append(e)
            time.sleep(0.01)   # a page's requests arrive in bursts with gaps, not as a solid wall of reads

    readers = [threading.Thread(target=read) for _ in range(3)]
    for t in readers:
        t.start()
    try:
        for n in range(3, 6):
            sc.rate("c-a", "p3", 2025, PSU, rating=n)
    finally:
        stop.set()
        for t in readers:
            t.join()
    assert not errors and sc.ballot("c-a")["items"][2]["rating"] == 5
