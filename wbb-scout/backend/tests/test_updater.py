"""Updates for staff copies: only a complete release is installed, nothing lands outside the app folder."""

import io
import zipfile

import pytest

from app import updater


def _zip(files: dict[str, str]) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o755 if name.endswith((".sh", ".command")) else 0o644) << 16
            z.writestr(info, text)
    return zipfile.ZipFile(io.BytesIO(buf.getvalue()))


GOOD = {"wbb-scout-9.9.9/backend/app/__init__.py": "", "wbb-scout-9.9.9/frontend/dist/index.html": "<html>",
        "wbb-scout-9.9.9/scripts/start.sh": "#!/bin/bash\n", "wbb-scout-9.9.9/VERSION": "9.9.9\n"}


def test_versions_compare_as_numbers():
    assert updater._key("0.10.0") > updater._key("0.9.3") and updater._key("v1.0") > updater._key("0.99.99")


def test_a_complete_release_unpacks_with_its_executable_bits(tmp_path):
    top = updater._safe_extract(_zip(GOOD), tmp_path)
    assert top.name == "wbb-scout-9.9.9" and (top / "VERSION").read_text().strip() == "9.9.9"
    assert (top / "scripts" / "start.sh").stat().st_mode & 0o111


@pytest.mark.parametrize("files, why", [
    ({**GOOD, "../evil.sh": "rm -rf ~"}, "outside its own folder"),
    ({"wbb-scout-9.9.9/backend/app/__init__.py": ""}, "not a complete"),
    ({**GOOD, "other/readme.txt": "x"}, "not a WBB Scout release"),
])
def test_a_bad_download_is_refused(tmp_path, files, why):
    with pytest.raises(updater.UpdateError, match=why):
        updater._safe_extract(_zip(files), tmp_path)


def test_a_development_copy_is_admin_and_never_overwritten():
    if not updater.is_checkout():
        pytest.skip("running from an unpacked copy, not a git clone")
    assert updater.role() == "admin"
    with pytest.raises(updater.UpdateError, match="git"):
        updater.install()


def test_no_update_source_is_reported_not_raised(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "wbb_update_repo", "", raising=False)
    info = updater.check()
    assert info["available"] is False and "No update source" in info["note"]
    monkeypatch.setattr(get_settings(), "wbb_update_repo", "not a repo", raising=False)
    assert "owner/repository" in updater.check()["note"]


def test_dataset_choice_and_weekly_update_timing(tmp_path, monkeypatch):
    from datetime import datetime, timedelta

    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "wbb_db_path", str(tmp_path / "t.duckdb"))
    monkeypatch.setattr(s, "synergy_client_id", "id")
    monkeypatch.setattr(s, "synergy_client_secret", "secret")
    p = updater.prefs()
    assert p["datasets"] == ["core", "events", "rosters", "intl", "grassroots", "college", "pro"] and p["auto_days"] == 7
    assert updater.auto_update_due() is False                      # nothing downloaded yet: the first one is the user's call
    p = updater.save_prefs(datasets=["pro", "nonsense"], last_update=(datetime.now() - timedelta(days=8)).isoformat())
    assert p["datasets"] == ["core", "events", "rosters", "pro"]   # the basic set is always kept
    assert updater.auto_update_due() is True
    assert updater.auto_update_due(now=datetime.now() - timedelta(days=3)) is False
    updater.save_prefs(auto_days=0)
    assert updater.auto_update_due() is False                      # switched off


def test_api_watch_reports_what_synergy_added(tmp_path, monkeypatch):
    from app import api_watch
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "t.duckdb"))
    spec = {"paths": {"/api/games": {"get": {"parameters": [{"in": "query", "name": "teamId"}]}}},
            "components": {"schemas": {"Player": {"properties": {"name": {}, "photoUrl": {}}}}}}
    assert api_watch.run(spec)["first_run"] is True and api_watch.status()["latest_change"] is None
    spec["components"]["schemas"]["Player"]["properties"]["wingspan"] = {}
    spec["paths"]["/api/games"]["get"]["parameters"].append({"in": "query", "name": "updated"})
    r = api_watch.run(spec)
    assert r["added"] == ["GET /api/games ?updated", "Player.wingspan"] and r["removed"] == []
    assert api_watch.status()["latest_change"]["added"] == r["added"]
    assert api_watch.run(spec)["added"] == []                      # nothing new the next time
