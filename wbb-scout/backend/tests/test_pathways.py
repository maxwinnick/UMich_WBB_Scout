"""Grassroots / high-school / WNBA lines from Synergy: who gets a page, who she is linked to, what leads her profile."""

import pytest

from app.config import get_settings
from app.etl.ingest_pathways import LEAGUES, LEVELS


def test_every_league_has_a_known_level():
    assert set(LEAGUES.values()) == set(LEVELS)
    assert LEAGUES["Nike Girls EYBL"] == "grassroots" and LEAGUES["High School Girls"] == "high_school" and LEAGUES["WNBA"] == "pro"
    assert LEAGUES["College Women"] == "college" and LEAGUES["Junior College - Women"] == "juco" and LEAGUES["International Women"] == "club"


@pytest.fixture
def path_db(tmp_path, monkeypatch):
    from app.db import connect

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "t.duckdb"))
    box = """INSERT INTO syn_path_box (player_id, season_id, league_abbr, league_name, level, season_name, season_year, name,
                                       team_name, division, games, minutes, possessions, points, fgm, fga, fta, off_reb, def_reb)
             VALUES """
    with connect() as con:
        con.execute(box + """
            ('e1', 'ngl25', 'NGL', 'Nike Girls EYBL', 'grassroots', '2025', 2025, 'Kai Jones', 'Team Durant 17U', 'Girls EYBL', 20, 500, 300, 330, 120, 260, 80, 20, 60),
            ('e0', 'ngl24', 'NGL', 'Nike Girls EYBL', 'grassroots', '2024', 2024, 'Kai Jones', 'Team Durant 16U', 'Girls EYBL 16U', 18, 400, 200, 200, 70, 170, 50, 10, 40),
            ('h1', 'hs26', 'HSG', 'High School Girls', 'high_school', '2025-2026', 2026, 'Kai Jones', 'Saint James (MD)', 'High School Girls', 1, 0, 20, 19, 5, 12, 9, 0, 1),
            ('x1', 'ngl21', 'NGL', 'Nike Girls EYBL', 'grassroots', '2021', 2021, 'Ava Stone', 'Cal Stars 17U', 'Girls EYBL', 15, 300, 150, 180, 60, 130, 40, 5, 30),
            ('w1', 'w26', 'W', 'WNBA', 'pro', '2026', 2026, 'Ava Stone', 'Seattle Storm', 'Western Conference', 30, 700, 300, 320, 110, 250, 60, 10, 80),
            ('solo', 'ngl25', 'NGL', 'Nike Girls EYBL', 'grassroots', '2025', 2025, 'No Career', NULL, NULL, 3, 40, 10, 8, 3, 9, 2, 0, 2)""")
        con.execute("""INSERT INTO syn_path_careers (career_id, player_id, season_id, league_abbr, team_id, team_name) VALUES
            ('kai', 'e1', 'ngl25', 'NGL', 't1', 'Team Durant 17U'), ('kai', 'e0', 'ngl24', 'NGL', 't0', 'Team Durant 16U'),
            ('kai', 'h1', 'hs26', 'HSG', 't2', 'Saint James (MD)'),
            ('ava', 'x1', 'ngl21', 'NGL', 't3', 'Cal Stars 17U'), ('ava', 'w1', 'w26', 'W', 't4', 'Seattle Storm'),
            ('ava', 'cw1', 'cw23', 'CW', 't5', 'Texas Longhorns')""")
        con.execute("INSERT INTO syn_player_seasons (player_id, season_id, season_year, name) VALUES ('cw1', 'cw23', 2023, 'Ava Stone')")
        con.execute("INSERT INTO syn_player_map (player_id, career_id) VALUES ('cw1', 'ava')")
        con.execute("""INSERT INTO recruits (source, class_year, rank, name, synergy_player_id) VALUES
            ('espn', 2026, 5, 'Kai Jones', NULL), ('espn', 2022, 9, 'Ava Stone', 'cw1'), ('espn', 2030, 1, 'No Career', NULL)""")
    from app.pathways import build_players

    assert build_players() == 3
    return tmp_path


def test_people_get_a_d1_link_a_class_year_and_an_espn_match(path_db):
    import pandas as pd

    from app.db import query_df

    p = query_df("SELECT * FROM path_players").set_index("person_id")
    assert p.loc["kai", ["levels", "seasons", "games", "est_class_year"]].tolist() == ["grassroots,high_school", 3, 39, 2026]
    assert pd.isna(p.loc["kai", "d1_player_id"]) and p.loc["kai", "recruit_rank"] == 5     # unlinked recruit: now has a page
    assert p.loc["ava", "d1_player_id"] == "ava" and p.loc["ava", "recruit_rank"] == 9      # same person ESPN already linked
    assert p.loc["solo", "name"] == "No Career" and pd.isna(p.loc["solo", "recruit_rank"])  # class too far off


def test_profile_leads_with_a_real_sample_not_a_one_game_showcase(path_db):
    from app.pathways import player

    for key in ("kai", "e1", "h1"):
        p = player(key)
        assert p["player"]["person_id"] == "kai"
    assert p["lines"]["season_name"].tolist() == ["2025-2026", "2025", "2024"]
    assert p["headline"]["season_name"] == "2025" and p["play_types_of"] == "Nike Girls EYBL 2025"
    assert player("ava")["lines"]["level"].tolist() == ["pro", "grassroots"]   # found by her D1 person id
    assert not player("ava")["lines"]["in_d1_log"].any()
    assert player("nobody") is None


def test_search_lists_prospects_without_d1_seasons(path_db):
    from app.search import pathway_players

    hits = pathway_players("kai", 10)
    assert [h["id"] for h in hits] == ["kai"] and hits[0]["href"] == "/players/kai"
    assert "class of 2026" in hits[0]["detail"] and "ESPN #5" in hits[0]["detail"]
    assert pathway_players("ava stone", 10) == []          # she has a D1 page, so she is listed there
