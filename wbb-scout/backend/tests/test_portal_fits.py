"""Transfer prospects: team, conference and stats must all describe the team the player most recently played for."""

import pandas as pd
import pytest

from app import teams


@pytest.fixture
def world(monkeypatch):
    det = {"team": {"name": "Michigan Wolverines", "conference": "Big Ten"}, "needs": [{"skill": "shooting", "need_score": 0.5}]}
    portal = pd.DataFrame([
        # still at the school she is leaving
        dict(source="synergy", cycle_year=2027, name="Ann Stay", from_team="Kent State Golden Flashes", to_team=None,
             status="IntendsToTransfer", synergy_player_id="p1"),
        # listed under her OLD school, but already playing for the new one this season
        dict(source="synergy", cycle_year=2027, name="Bea Moved", from_team="LSU Tigers", to_team="Baylor Bears",
             status="Committed", synergy_player_id="p2"),
        # listing says one school, stats say she most recently played somewhere else (two moves)
        dict(source="synergy", cycle_year=2027, name="Cal Twice", from_team="Harvard Crimson", to_team=None,
             status="IntendsToTransfer", synergy_player_id="p3"),
        # linked to a different person's stats
        dict(source="synergy", cycle_year=2027, name="Desirae Ashton", from_team="Bucknell Bison", to_team=None,
             status="IntendsToTransfer", synergy_player_id="p4"),
        # the same player twice: Synergy's status should win over the inferred move
        dict(source="synergy_derived", cycle_year=2027, name="Ann Stay", from_team="Somewhere Else", to_team="X",
             status=None, synergy_player_id="p1"),
    ])
    row = dict(season_year=2027, minutes=600, usage_proxy=.2, ppp=1.0, cis_pct=70.0, offensive_role="Wing", **{"shooting|str": 80.0})
    pb = pd.DataFrame([
        dict(player_id="p1", name="Ann Stay", team_name="Kent State Golden Flashes", conference="MAC", **row),
        dict(player_id="p2", name="Bea Moved", team_name="Baylor Bears", conference="Big 12", **row),
        dict(player_id="p3", name="Cal Twice", team_name="Vanderbilt Commodores", conference="SEC", **row),
        dict(player_id="p4", name="Saniyah King", team_name="Seton Hall Pirates", conference="Big East", **row),
    ])
    monkeypatch.setattr(teams, "team_detail", lambda *a: det)
    monkeypatch.setattr(teams, "player_buckets", lambda: pb)
    monkeypatch.setattr(teams, "views", lambda: type("V", (), {"portal": portal, "settings": {}})())
    return teams.portal_fits("mich", 2027, 50)


def test_team_and_conference_come_from_the_most_recent_team(world):
    by = {r["name"]: r for r in world}
    assert (by["Ann Stay"]["from_team"], by["Ann Stay"]["from_conference"]) == ("Kent State Golden Flashes", "MAC")
    assert (by["Cal Twice"]["from_team"], by["Cal Twice"]["from_conference"]) == ("Vanderbilt Commodores", "SEC")
    assert by["Ann Stay"]["status"] == "IntendsToTransfer" and by["Ann Stay"]["step_up"] is True


def test_players_already_at_their_new_school_and_mislinked_listings_are_left_out(world):
    assert sorted(r["name"] for r in world) == ["Ann Stay", "Cal Twice"]


def test_same_person_allows_nicknames_but_not_different_people():
    assert teams._same_person("Ny'Ceara Pryor", "NyCeara Pryor") and teams._same_person("Kate Koval", "Kateryna Koval")
    assert not teams._same_person("Desirae Ashton", "Saniyah King")
