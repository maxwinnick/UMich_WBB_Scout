"""Stage-1 readiness: the Synergy probe really sends a request, and the API behaves on an empty install and bad input."""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.sources import synergy
from app.sources.synergy import SynergyClient, SynergyError


class _Settings:
    synergy_configured = True
    synergy_base_url = "https://synergy.invalid"


def _client(monkeypatch, get):
    c = SynergyClient(_Settings())
    monkeypatch.setattr(c, "_access_token", lambda: "t")
    monkeypatch.setattr(c, "get", get)
    return c


def test_ping_sends_one_small_request(monkeypatch):
    calls = []
    c = _client(monkeypatch, lambda path, **p: calls.append((path, p)) or {"data": []})
    assert c.ping() >= 0
    assert calls == [("/api/leagues", {"skip": 0, "take": 1})]


def test_ping_measures_a_slow_response(monkeypatch):
    ticks = iter([100.0, 112.5])
    monkeypatch.setattr(synergy.time, "monotonic", lambda: next(ticks))
    assert _client(monkeypatch, lambda path, **p: {"data": [{}]}).ping() == 12.5


@pytest.mark.parametrize("err", [SynergyError("401 - token rejected"), SynergyError("503 on /api/leagues"), OSError("down")])
def test_probe_returns_none_when_synergy_fails_and_closes_the_client(monkeypatch, err):
    from app.commands import setup

    closed = []

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            closed.append(True)

        def ping(self):
            raise err

    monkeypatch.setattr(setup, "get_settings", lambda: _Settings())
    monkeypatch.setattr(synergy, "SynergyClient", Fake)
    assert setup._probe_synergy() is None
    assert closed == [True]


def test_probe_skips_without_credentials(monkeypatch):
    from app.commands import setup

    monkeypatch.setattr(setup, "get_settings", lambda: type("S", (), {"synergy_configured": False})())
    assert setup._probe_synergy() is None


def test_current_season_rolls_over_in_november():
    from datetime import date

    from app.config import current_season

    assert current_season(date(2026, 10, 31)) == 2026
    assert current_season(date(2026, 12, 17)) == 2027


# ---- API on an empty install -------------------------------------------------

@pytest.fixture
def api(tmp_path, monkeypatch):
    from app import analytics, teams
    from app.api.main import app
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "empty.duckdb"))

    def reset():
        analytics._cache.clear()
        analytics._version.update(value=0.0, checked=0.0)
        for f in vars(teams).values():
            if hasattr(f, "cache_clear"):
                f.cache_clear()

    reset()
    yield TestClient(app)
    reset()


def test_empty_install_answers_without_server_errors(api):
    st = api.get("/api/status").json()
    assert st["data_source"] == "empty"
    assert st["freshness"]["through_season"] is None and st["freshness"]["covers_current_season"] is False
    assert api.get("/api/teams").json()["teams"] == []
    for path in ("/api/teams/x", "/api/teams/x/fits", "/api/teams/x/deep"):
        r = api.get(path)
        assert r.status_code == 404 and "No team seasons" in r.json()["detail"], path
    assert api.get("/api/recruits").json() == []
    assert api.get("/api/overview").json()["kpis"] == {}


def test_limits_are_bounded(api):
    assert api.get("/api/recruits?limit=0").status_code == 422
    assert api.get("/api/recruits?limit=999999").status_code == 422
    assert api.get("/api/teams/x/fits?limit=100000").status_code == 422


def test_recruit_search_is_literal_and_sort_is_whitelisted(api, monkeypatch):
    from app.api import main

    r = pd.DataFrame({"name": ["A (Jr.)", "B"], "committed_school": ["X", None], "rank": [2, 1],
                      "class_year": [2024, 2024], "college_role": ["G", "F"], "region": ["MW", "S"], "_order": [0, 1]})
    monkeypatch.setattr(main, "views", lambda: type("V", (), {"recruits": r})())
    assert [x["name"] for x in api.get("/api/recruits").json()] == ["B", "A (Jr.)"]
    assert [x["name"] for x in api.get("/api/recruits", params={"q": "(jr"}).json()] == ["A (Jr.)"]  # an invalid regex
    assert api.get("/api/recruits", params={"q": "["}).json() == []
    for bad in ("nope", "_order", "rank; drop"):
        assert api.get("/api/recruits", params={"sort": bad}).status_code == 400


def test_freshness_reports_coverage_not_just_origin():
    from app.api.main import _freshness
    from app.config import current_season

    cur = current_season()
    v = type("V", (), {"source": "live", "seasons": pd.DataFrame({"season_year": [cur - 2, cur - 1]})})()
    f = _freshness(v, {"synergy_last_ingest": "2026-10-18T00:00:00+00:00"})
    assert f == {"current_season": cur, "through_season": cur - 1, "covers_current_season": False,
                 "updated_at": "2026-10-18T00:00:00+00:00"}
    v.seasons = pd.DataFrame({"season_year": [cur]})
    assert _freshness(v, {})["covers_current_season"] is True
    demo = type("V", (), {"source": "demo", "seasons": v.seasons})()
    assert _freshness(demo, {"synergy_last_ingest": "x"})["updated_at"] is None


def test_built_web_app_is_served_with_spa_fallback_and_api_still_wins(tmp_path, monkeypatch):
    import importlib

    from app.api import main

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "a.js").write_text("js")
    (tmp_path / "secret.txt").write_text("no")
    monkeypatch.setenv("WBB_UI_DIR", str(dist))
    try:
        c = TestClient(importlib.reload(main).app)
        assert c.get("/").text == "<html>app</html>"
        assert c.get("/recruits").text == "<html>app</html>"  # client-side route
        assert c.get("/assets/a.js").text == "js"
        assert c.get("/assets/missing.js").status_code == 404
        assert c.get("/api/nope").status_code == 404 and "html" not in c.get("/api/nope").text
        assert c.get("/..%2Fsecret.txt").text == "<html>app</html>"  # nothing outside the build is readable
    finally:
        monkeypatch.delenv("WBB_UI_DIR")
        importlib.reload(main)
