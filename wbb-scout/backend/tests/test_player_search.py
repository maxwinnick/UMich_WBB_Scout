"""A player with no D1 seasons must still be findable by name and have a page (the Sarah Cisse bug)."""

import pandas as pd
import pytest

from app.config import get_settings
from app.etl.ingest_intl import _club_year
from app.intl_model import fold
from app.search import name_match


def test_fold_ignores_case_accents_and_spacing():
    assert fold("  Sarah   Cissé ") == "sarah cisse"
    assert fold(None) == ""


def test_name_match_needs_every_word_in_any_order():
    names = pd.Series(["Sarah  Cissé", "Manoe Cisse", "Sarah Strong", None])
    assert name_match(names, "cisse sarah").tolist() == [True, False, False, False]
    assert name_match(names, "CISSE").tolist() == [True, True, False, False]


def test_club_season_year_is_the_spring_year():
    assert [_club_year(n) for n in ("2025-26", "2026-27", "2023-2024", "2024", None)] == [2026, 2027, 2024, 2024, None]


@pytest.fixture
def intl_db(tmp_path, monkeypatch):
    from app.db import connect

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "t.duckdb"))
    with connect() as con:
        con.execute("""INSERT INTO intl_players (career_id, name, country, status, best_comp, last_fiba_year, youth_minutes,
                                                 proj_fresh, d1_player_id, d1_first_team)
                       VALUES ('c1', 'Sarah  Cissé', 'France', 'Prospect', 'FIBA Europe U20 - Division A', 2026, 717, 45, NULL, NULL),
                              ('c2', 'Manoe Cisse', 'France', 'Other', 'FIBA Europe U20 - Division A', 2024, 20, NULL, NULL, NULL),
                              ('c3', 'Linked Cisse', 'Mali', 'D1', 'FIBA U19 World Championship', 2023, 300, 60, 'd1x', 'Utah')""")
        con.execute("""INSERT INTO syn_intl_careers (career_id, player_id, season_id, league_abbr, team_id, team_name)
                       VALUES ('c1', 'youth1', 's26', 'NW', 't1', 'France U20'), ('c1', 'senior1', 's26', 'NW', 't2', 'France'),
                              ('c1', 'club1', 'iw27', 'IW', 't3', 'Lattes Montpellier')""")
        con.execute("INSERT INTO syn_intl_competitions (comp_id, name, age_tier, youth) VALUES ('q', 'FIBA Eurobasket Qualifications', 'Senior', FALSE)")
        con.execute("""INSERT INTO syn_intl_box (player_id, season_id, comp_id, season_year, name, team_name, games, minutes, points,
                                                 fgm, fga, fg3m, fg3a, ftm, fta, off_reb, def_reb, assists, steals, blocks, turnovers)
                       VALUES ('senior1', 's26', 'q', 2026, 'Sarah Cisse', 'France', 3, 34, 16, 6, 11, 2, 5, 2, 2, 2, 4, 1, 2, 0, 0)""")
        con.execute("""INSERT INTO syn_intl_club_box (player_id, season_id, season_name, season_year, league_abbr, team_name, games,
                                                      minutes, points, fga, fta, off_reb, def_reb)
                       VALUES ('club1', 'iw27', '2026-27', 2027, 'IW', 'Lattes Montpellier', 6, 154, 111, 84, 13, 22, 36)""")
    return tmp_path


def test_search_finds_her_whatever_the_board_filters_are(intl_db):
    from app.intl_model import prospects, search

    assert search("sarah cisse")["career_id"].tolist() == ["c1"]
    assert search("cisse", unlinked_only=True)["career_id"].tolist() == ["c1", "c2"]
    # the board hides low-minute and non-prospect players; a name query does not
    assert prospects(status="Prospect")["career_id"].tolist() == ["c1"]
    assert set(prospects(status="Prospect", q="cissé")["career_id"]) == {"c1", "c2", "c3"}


def test_any_of_her_ids_opens_her_page_with_senior_and_club_lines(intl_db):
    from app.intl_model import player

    for key in ("c1", "youth1", "senior1", "club1"):
        p = player(key, by_name=False)
        assert p["player"]["career_id"] == "c1"
    assert p["lines"]["comp"].tolist() == ["FIBA Eurobasket Qualifications"]
    assert p["club"][["season_name", "team_name", "points", "rebounds"]].iloc[0].tolist() == ["2026-27", "Lattes Montpellier", 111, 58]
    assert player("sarah", by_name=False) is None       # an unknown id is not "a name a bit like it"
    assert player("sarah")["player"]["career_id"] == "c1"  # the assistant may still pass a name


def test_app_search_lists_international_players_without_a_d1_page(intl_db):
    from app.search import intl_players

    hits = intl_players("cisse", 10, skip_ids={"d1x"})
    assert [h["id"] for h in hits] == ["c1", "c2"]         # c3 is listed with her D1 page instead
    assert hits[0]["href"] == "/players/c1" and "France" in hits[0]["detail"]


def test_senior_only_and_low_minute_players_get_a_row(intl_db):
    """No youth minutes means no projection, not no page."""
    from app.db import connect
    from app.intl_model import other_people

    with connect() as con:
        con.execute("INSERT INTO syn_intl_competitions (comp_id, name, age_tier, youth) VALUES ('y', 'FIBA Europe U18 - Division A', 'U18', TRUE)")
        con.execute("""INSERT INTO syn_intl_careers (career_id, player_id, season_id, league_abbr, team_id, team_name)
                       VALUES ('c9', 'vet1', 's26', 'NW', 't2', 'France')""")
        con.execute("""INSERT INTO syn_intl_box (player_id, season_id, comp_id, season_year, name, country, games, minutes, points)
                       VALUES ('vet1', 's26', 'q', 2026, 'Marine Veteran', 'France', 5, 140, 80),
                              ('kid1', 's26', 'y', 2026, 'Brief Cameo', 'Spain', 1, 6, 2),
                              ('dnp1', 's26', 'y', 2026, 'Never Played', 'Spain', 0, 0, 0)""")
    links = pd.DataFrame({"career_id": ["c9"], "d1_player_id": [None], "first_cw_year": [None], "other_leagues": ["IW"]})
    d1 = pd.DataFrame(columns=["fresh_pct", "outcome_pct", "outcome_tier", "d1_first_team", "d1_last_team", "d1_seasons"])
    out = other_people({"c1"}, links, d1).set_index("career_id")
    assert out["status"].to_dict() == {"c9": "Senior", "kid1": "Other"}   # c1 already has a row; no games = no row
    assert out.loc["c9", ["name", "country", "best_comp", "last_fiba_year", "other_leagues"]].tolist() == \
        ["Marine Veteran", "France", "FIBA Eurobasket Qualifications", 2026, "IW"]
    assert (out["youth_minutes"] == 0).all()


def test_a_player_with_no_career_record_still_gets_her_lines(intl_db):
    from app.db import connect
    from app.intl_model import player

    with connect() as con:
        con.execute("""INSERT INTO syn_intl_box (player_id, season_id, comp_id, season_year, name, games, minutes, points,
                                                 off_reb, def_reb) VALUES ('solo1', 's26', 'q', 2026, 'Solo Player', 4, 90, 40, 3, 9)""")
        con.execute("INSERT INTO intl_players (career_id, name, status, youth_minutes) VALUES ('solo1', 'Solo Player', 'Senior', 0)")
    p = player("solo1", by_name=False)
    assert p["lines"][["comp", "games", "points", "rebounds"]].iloc[0].tolist() == ["FIBA Eurobasket Qualifications", 4, 40, 12]
