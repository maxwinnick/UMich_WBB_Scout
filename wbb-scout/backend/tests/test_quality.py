"""Data-quality checks, overrides and confidence on synthetic rows (no database)."""

import json

import pandas as pd
import pytest

from app import quality as q


def recruits(*rows):
    cols = ["espn_recruit_id", "name", "class_year", "rank", "grade", "height_in", "hometown", "state", "high_school",
            "committed_school", "aau_program", "espn_athlete_id", "synergy_player_id", "person_id"]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols)


def seasons(*rows):
    cols = ["person_id", "season_year", "name", "team_name", "games", "minutes", "points", "height_in"]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols)


def checks(found, name=None):
    return [i for i in found if name is None or i["check_name"] == name]


R_OK = ("r1", "Ava Stone", 2021, 10, 97, 72, "Dallas, TX", "TX", "Lake High School", "Texas", None, "e1", "s1", "p1")
S_OK = [("p1", 2022, "Ava Stone", "Texas Longhorns", 30, 800, 300, 72),
        ("p1", 2023, "Ava Stone", "Texas Longhorns", 32, 900, 400, 72)]


def test_issue_ids_are_stable_and_distinct():
    a = q.issue("person", "p1", "A", "height_conflict", "warn", x=1)
    b = q.issue("person", "p1", "A", "height_conflict", "error", x=9)
    c = q.issue("person", "p1", "A", "height_conflict", "warn", "other")
    assert a["issue_id"] == b["issue_id"] != c["issue_id"]


def test_duplicate_people_and_recruit_links():
    d = q.QAData(
        recruits=recruits(R_OK, ("r2", "Ava Stone", 2020, 90, 92, 72, "Dallas, TX", "TX", "Lake High School", None, None, None, "s1", "p1")),
        seasons=seasons(("p1", 2021, "Ava Stone", "Iowa Hawkeyes", 30, 500, 100, 70),
                        ("p2", 2022, "Ava Stone", "Drake Bulldogs", 30, 500, 100, 70),
                        ("p3", 2022, "Mia Lee", "Iowa Hawkeyes", 30, 500, 100, 70)))
    found = q.check_duplicate_people(d)
    assert {i["check_name"] for i in found} == {"duplicate_person", "duplicate_recruit_link", "duplicate_recruit"}
    dup = checks(found, "duplicate_person")[0]
    assert dup["entity_id"] == "p2" and dup["details"]["other_person_id"] == "p1"


def test_overlapping_same_name_players_are_not_duplicates():
    d = q.QAData(recruits=recruits(), seasons=seasons(("a", 2022, "Jada Smith", "X", 1, 1, 1, 70),
                                                      ("b", 2022, "Jada Smith", "Y", 1, 1, 1, 70)))
    assert q.check_duplicate_people(d) == []


def test_unlinked_high_ranked_recruits():
    d = q.QAData(recruits=recruits(R_OK,
                                   ("r2", "Top Miss", 2021, 5, 98, 70, None, None, None, "UConn", None, None, None, None),
                                   ("r3", "Mid Miss", 2021, 60, 93, 70, None, None, None, "UConn", None, None, None, None),
                                   ("r4", "Unranked", 2021, 150, 88, 70, None, None, None, None, None, None, None, None),
                                   ("r5", "Not yet", 2023, 3, 98, 70, None, None, None, None, None, None, None, None)),
                 seasons=seasons(*S_OK))
    found = q.check_unlinked_recruits(d)
    assert {(i["entity_id"], i["severity"]) for i in found} == {("r2", "error"), ("r3", "warn")}


def test_height_conflicts_across_sources():
    ea = pd.DataFrame([{"espn_athlete_id": "e1", "name": "Ava Stone", "city": "Dallas", "state": "TX", "country": "USA", "height_in": 66.0}])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), espn_athletes=ea)
    (i,) = q.check_height_conflicts(d)
    assert i["severity"] == "error" and i["details"]["spread_in"] == 6
    # within tolerance -> nothing
    ea.loc[0, "height_in"] = 71.0
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), espn_athletes=ea)
    assert q.check_height_conflicts(d) == []


def test_height_conflict_uses_official_rosters_when_present():
    off = pd.DataFrame([{"person_id": "p1", "season_year": 2023, "name": "Ava Stone", "height_in": 76}])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), official_rosters=off)
    (i,) = q.check_height_conflicts(d)
    assert i["details"]["official"] == 76


def test_hometown_conflicts_state_vs_city_vs_prep():
    ea = pd.DataFrame([{"espn_athlete_id": "e1", "name": "Ava Stone", "city": "Tulsa", "state": "OK", "country": "USA", "height_in": 72.0}])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), espn_athletes=ea)
    (i,) = q.check_hometown_conflicts(d)
    assert i["severity"] == "warn" and i["details"]["other"] == "Tulsa, OK"
    prep = list(R_OK)
    prep[8] = "Montverde Academy"
    d = q.QAData(recruits=recruits(tuple(prep)), seasons=seasons(*S_OK), espn_athletes=ea)
    assert q.check_hometown_conflicts(d)[0]["severity"] == "info"
    ea.loc[0, ["city", "state"]] = ["Plano", "TX"]
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), espn_athletes=ea)
    assert q.check_hometown_conflicts(d)[0]["severity"] == "info"


def test_high_school_conflict_ignores_all_star_teams():
    career = pd.DataFrame([
        {"person_id": "p1", "league_abbr": "HSG", "season_year": 2020, "team_name": "Team West"},
        {"person_id": "p1", "league_abbr": "HSG", "season_year": 2020, "team_name": "Lake Eagles (TX)"},
    ])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), career=career)
    assert q.check_high_school_conflicts(d) == []
    career.loc[1, "team_name"] = "Westlake Chaparrals (TX)"
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), career=career)
    (i,) = q.check_high_school_conflicts(d)
    assert i["details"]["other"] == ["Westlake Chaparrals (TX)"]


def test_class_year_mismatch():
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(("p1", 2019, "Ava Stone", "X", 30, 500, 100, 72)))
    (i,) = q.check_class_years(d)
    assert i["severity"] == "error"
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(("p1", 2021, "Ava Stone", "X", 30, 500, 100, 72)))
    assert q.check_class_years(d)[0]["severity"] == "info"  # mid-year enrollee
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK))
    assert q.check_class_years(d) == []
    # R_OK is the class of 2021; a 15U summer in 2020 implies the class of 2023
    pw = pd.DataFrame([{"league_abbr": "AdG", "league_name": "Adidas Girls", "player_id": "9", "name": "Ava Stone",
                        "season_year": 2020, "division": "15U", "est_class_year": 2023, "person_id": "p1"}])  # too old for 15U
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(), pathways=pw)
    (i,) = q.check_class_years(d)
    assert i["entity_type"] == "circuit_player" and i["details"]["recruit_class"] == 2021
    pw.loc[0, "est_class_year"] = 2019  # playing up two years is normal for a top recruit
    assert q.check_class_years(q.QAData(recruits=recruits(R_OK), seasons=seasons(), pathways=pw)) == []


def test_impossible_values():
    bad = list(R_OK)
    bad[5] = 90
    cs = pd.DataFrame([{"league_abbr": "AdG", "league_name": "Adidas Girls", "player_id": "1", "name": "X", "season_year": 2025,
                        "division": "17U", "team_name": "T", "games": 5, "points": 305, "rebounds": 25, "fgm": 9, "fga": 8,
                        "fg3m": 1, "fg3a": 4, "ftm": 2, "fta": 2}])
    d = q.QAData(recruits=recruits(tuple(bad)), seasons=seasons(("p1", 2022, "Ava Stone", "X", 60, 500, 100, 72)),
                 pathways=cs)
    found = q.check_impossible_values(d)
    assert {i["entity_type"] for i in found} == {"recruit", "person", "circuit_player"}


def test_aau_conflicts():
    career = pd.DataFrame([
        {"person_id": "p1", "league_abbr": "AdG", "season_year": 2020, "team_name": "Houston Hoops 17U"},
        {"person_id": "p1", "league_abbr": "NGL", "season_year": 2020, "team_name": "Cal Stars 17U"},
    ])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), career=career)
    assert [i["severity"] for i in q.check_aau_conflicts(d)] == ["info"]  # two shoe circuits in one summer


def test_team_mismatch_uses_learned_team_names():
    es = pd.DataFrame([
        {"espn_athlete_id": "e1", "season_year": 2022, "name": "Ava Stone", "team_name": "Texas"},
        {"espn_athlete_id": "e1", "season_year": 2023, "name": "Ava Stone", "team_name": "Baylor"},
    ])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK), espn_seasons=es)
    (i,) = q.check_team_mismatch(d)
    assert i["details"] == {"season_year": 2023, "synergy": "Texas Longhorns", "espn": "Baylor"}


def test_missing_origins_and_stale_ingests():
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK, ("p9", 2023, "No Home", "X", 30, 900, 1, 70)),
                 espn_athletes=pd.DataFrame(columns=["espn_athlete_id", "name", "city", "state", "country", "height_in"]))
    assert [i["entity_id"] for i in q.check_missing_origins(d)] == ["p9"]
    now = pd.Timestamp("2026-10-28", tz="UTC")
    d = q.QAData(meta={"synergy_last_ingest": "2026-10-20T00:00:00+00:00", "espn_recruits_last_ingest": "2025-01-01T00:00:00+00:00"}, now=now)
    found = {i["entity_id"]: i["severity"] for i in q.check_stale_ingests(d)}
    assert "synergy_last_ingest" not in found
    assert found["espn_recruits_last_ingest"] == "error"
    assert found["pathways_last_ingest"] == "warn"  # never ingested


def test_confidence_rewards_corroboration_and_penalizes_issues():
    ea = pd.DataFrame([{"espn_athlete_id": "e1", "name": "Ava Stone", "city": "Dallas", "state": "TX", "country": "USA", "height_in": 72.0}])
    d = q.QAData(recruits=recruits(R_OK), seasons=seasons(*S_OK, ("p2", 2023, "Zed", "X", 30, 900, 1, 70)), espn_athletes=ea)
    iss = pd.DataFrame([q.issue("person", "p2", "Zed", "height_conflict", "error"),
                        q.issue("person", "p2", "Zed", "missing_origin", "info"),
                        {**q.issue("person", "p1", "Ava", "hometown_conflict", "warn")}]).assign(status=["open", "open", "ignored"])
    c = q.confidence(d, iss).set_index("entity_id")
    assert c.at["p1", "score"] == 85  # base + recruit + espn link; ignored issue doesn't count
    assert c.at["p2", "score"] == 32
    assert json.loads(c.at["p1", "factors"])["espn_recruit_link"] == 15
    assert q.confidence_band(85) == "high" and q.confidence_band(32) == "low"


def test_apply_overrides():
    df = pd.DataFrame({"espn_recruit_id": ["r1", "r2"], "height_in": [72, 70], "synergy_player_id": ["s1", None],
                       "hometown": ["A", "B"]})
    ov = pd.DataFrame([
        {"entity_type": "recruit", "entity_id": "r1", "field": "height_in", "value": "68"},
        {"entity_type": "recruit", "entity_id": "r2", "field": "synergy_player_id", "value": "s9"},
        {"entity_type": "recruit", "entity_id": "r1", "field": "not_a_column", "value": "x"},
        {"entity_type": "person", "entity_id": "r1", "field": "hometown", "value": "Z"},
        {"entity_type": "recruit", "entity_id": "r1", "field": "synergy_player_id", "value": "null"},
    ])
    out = q.apply_overrides(df, "recruit", overrides=ov)
    assert out["height_in"].tolist() == [68, 70]
    assert pd.isna(out.at[0, "synergy_player_id"]) and out.at[1, "synergy_player_id"] == "s9"  # "null" unlinks
    assert out["hometown"].tolist() == ["A", "B"]
    assert df["height_in"].tolist() == [72, 70]  # input untouched
    assert q.apply_overrides(df, "person", overrides=ov).equals(df)  # no player_id column


def test_find_issues_runs_every_check_on_empty_data():
    found = q.find_issues(q.QAData(recruits=recruits(), seasons=seasons()))
    assert set(found["check_name"]) == {"stale_ingest"}  # nothing to check but the (missing) ingests


@pytest.mark.parametrize("name", list(q.CHECKS))
def test_each_check_tolerates_empty_frames(name):
    d = q.QAData(recruits=recruits(), seasons=seasons())
    assert isinstance(q.CHECKS[name](d), list)


def test_circuit_identity_conflict():
    pw = pd.DataFrame([
        {"league_abbr": "UAG", "season_year": 2023, "player_id": "x1", "team_name": "Texas U 17U", "name": "Brooklyn Alexander",
         "person_id": "p1", "person_name": "Brynn Eshoo"},
        {"league_abbr": "UAG", "season_year": 2023, "player_id": "x2", "team_name": "MBA 17U", "name": "Camryn Vanden Bosch",
         "person_id": "p2", "person_name": "Camryn VandenBosch"},
        {"league_abbr": "UAG", "season_year": 2023, "player_id": "x3", "team_name": "MBA 16U", "name": "Not In College",
         "person_id": None, "person_name": None},
    ])
    (i,) = q.check_circuit_identity(q.QAData(pathways=pw))
    assert i["entity_id"] == "p1" and i["details"]["circuit_name"] == "Brooklyn Alexander"
