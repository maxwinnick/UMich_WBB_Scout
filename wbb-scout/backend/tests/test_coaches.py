"""Coaching staff: parsers against real fixture pages; identity / moves / trees on synthetic staffs."""

import gzip
from pathlib import Path

import pandas as pd
import pytest

from app.coaches import assign_ids, moves, name_key, tenures, tree_edges
from app.sources.rosters.coaches import norm_title, parse_coaches
from app.staff_integrity import resolve, season_confidence

FIX = Path(__file__).parent / "fixtures" / "rosters"


def page(name: str) -> str:
    p = FIX / name
    return gzip.open(p, "rt").read() if p.suffix == ".gz" else p.read_text()


def test_sidearm_nuxt_staff():
    rows, kind = parse_coaches(page("sidearm_nuxt_michigan_2021-22.html.gz"))
    assert kind == "nuxt" and rows[0]["name"] == "Kim Barnes Arico" and rows[0]["title_norm"] == "HC"
    moore = next(r for r in rows if r["name"] == "Carrie Moore")
    assert moore["title_norm"] == "AC" and moore["is_recruiting"]
    assert rows[0]["image_url"].startswith("https://mgoblue.com/")


def test_sidearm_embedded_staff():
    rows, kind = parse_coaches(page("sidearm_embedded_bradley_2026-27.html.gz"))
    assert kind == "embedded" and len(rows) == 7
    assert rows[0]["name"] == "Chaia Meier" and rows[0]["title_norm"] == "HC"
    assert [r["title_norm"] for r in rows].count("AHC") == 1
    assert rows[0]["email"].endswith("bradley.edu") and rows[0]["phone"] is None  # email in phone field dropped


def test_wmt_staff():
    rows, kind = parse_coaches(page("wmt_nuxt_iowa_2021-22.html.gz"))
    by = {r["name"]: r for r in rows}
    assert kind == "nuxt" and len(rows) == 8
    assert by["Lisa Bluder"]["title_norm"] == "HC" and by["Jan Jensen"]["title_norm"] == "AHC"
    assert by["Hannah Bluder"]["title_norm"] == "DBO" and by["Lindsay Alexander"]["title_norm"] == "Strength"


def test_no_staff_pages():
    assert parse_coaches(page("presto_table_tennessee_tech_2023-24.html"))[0] == []


def test_legacy_markup():
    html = """<ul><li class="sidearm-roster-coach"><div class="sidearm-roster-coach-name">Jane Doe</div>
    <div class="sidearm-roster-coach-title">Head Coach</div></li>
    <li class="sidearm-roster-coach"><div class="sidearm-roster-coach-name">Ann Lee</div>
    <div class="sidearm-roster-coach-title">Associate Head Coach</div></li></ul>"""
    rows, kind = parse_coaches(html)
    assert kind == "legacy" and [r["title_norm"] for r in rows] == ["HC", "AHC"]


@pytest.mark.parametrize("title,code,rec", [
    ("Associate Head Coach / Recruiting Coordinator", "AHC", True),
    ("Assistant Head Coach", "AHC", False),
    ("P. Sue Beckwith, MD, Head Women's Basketball Coach", "HC", False),
    ("Director of Basketball Operations", "DBO", False),
    ("Director of Player Development", "DPD", False),
    ("Graduate Assistant", "GA", False),
    ("Video Coordinator", "Video", False),
    ("Assistant Coach", "AC", False),
])
def test_norm_title(title, code, rec):
    assert norm_title(title) == (code, rec)


def _staff(rows):
    """Minimal raw staff frame: (team, season, name, title_norm) tuples."""
    return pd.DataFrame(rows, columns=["team_id", "season_year", "name", "title_norm"]).assign(
        title=None, sort_order=0, image_url=None, source="site", url=None)


def _ov(*rows):
    """staff_overrides rows: (team, season, name, action, title_norm)."""
    return pd.DataFrame(rows, columns=["team_id", "season_year", "name", "action", "title_norm"])


# --- identity, carousel, trees -------------------------------------------------

def test_carousel_and_tree():
    rows = []
    for y in (2022, 2023, 2024):
        rows += [("A", y, "Hank Head", "HC")]
        rows += [("B", y, "Bea Boss", "HC")] if y < 2024 else []
    rows += [("A", 2022, "Amy Asst", "AC"), ("A", 2023, "Amy Asst", "AHC"), ("B", 2024, "Amy Asst", "HC")]
    rows += [("B", 2022, "Cal Coach", "AC"), ("B", 2023, "Cal Coach", "AC")]
    df = assign_ids(_staff(rows))
    covered = set(zip(df["team_id"], df["season_year"]))
    mv = moves(df, covered)
    amy = mv[mv["coach_id"] == "c-amy-asst"].set_index("season_year")["kind"].to_dict()
    assert amy == {2023: "promotion", 2024: "hire_hc"}
    assert set(mv[mv["coach_id"] == "c-bea-boss"]["kind"]) == {"departure"}
    assert len(tenures(df, covered).query("coach_id == 'c-amy-asst'")) == 2
    e = tree_edges(df)
    row = e[(e["head_id"] == "c-hank-head") & (e["assistant_id"] == "c-amy-asst")].iloc[0]
    assert row["seasons"] == 2 and row["graduated"]


def test_same_name_two_schools_split():
    rows = [("A", 2022, "Sam Smith", "AC"), ("B", 2022, "Sam Smith", "AC"),
            ("A", 2023, "Sam Smith", "AC"), ("B", 2023, "Sam Smith", "AHC")]
    df = assign_ids(_staff(rows))
    assert df["coach_id"].nunique() == 2 and df["needs_review"].all()
    assert df[df["team_id"] == "A"]["coach_id"].nunique() == 1


def test_name_key():
    assert name_key("Dr. José Núñez Jr.") == "jose nunez"


# --- resolution: stale listings, inference, overrides ----------------------------

def test_offseason_edit_marked_stale():
    # coach at A through 2025, hired by B after 2025; B's 2025 page was edited to show her too
    raw = _staff([("A", 2024, "Ann Coach", "HC"), ("A", 2025, "Ann Coach", "HC"),
                  ("B", 2025, "Ann Coach", "HC"), ("B", 2026, "Ann Coach", "HC"), ("B", 2024, "Old Boss", "HC")])
    res = resolve(raw)
    assert list(res.excluded[["team_id", "season_year", "reason"]].itertuples(index=False, name=None)) == [("B", 2025, "stale")]
    assert assign_ids(res.live).query("name == 'Ann Coach'")["coach_id"].nunique() == 1


def test_infer_hc_and_gap_fill():
    raw = _staff([("A", 2022, "Hank Head", "HC"), ("A", 2022, "Amy Asst", "AC"),
                  ("A", 2023, "Hank Head", "Other"), ("A", 2023, "Amy Asst", "AC"),   # endowed title missed
                  ("A", 2024, "Hank Head", "HC"), ("A", 2024, "Amy Asst", "AC"),
                  ("A", 2026, "Hank Head", "HC"), ("A", 2026, "Amy Asst", "AC")])     # 2025 page missing
    live = resolve(raw).live
    y23 = live.query("season_year == 2023 and name == 'Hank Head'").iloc[0]
    assert y23["title_norm"] == "HC" and y23["inferred"]
    y25 = live.query("season_year == 2025")
    assert set(y25["name"]) == {"Hank Head", "Amy Asst"} and y25["inferred"].all() and (y25["provenance"] == "inferred").all()


def test_no_gap_fill_across_coaching_change():
    live = resolve(_staff([("A", 2022, "Old Boss", "HC"), ("A", 2024, "New Boss", "HC")])).live
    assert live.query("season_year == 2023").empty


def test_overrides_hc_add_title():
    raw = _staff([("A", 2022, "Jane Doe", "Other"), ("A", 2022, "Ann Lee", "HC"), ("A", 2022, "Bo Ray", "Other")])
    live = resolve(raw, _ov(("A", 2022, "Jane Doe", "hc", "HC"), ("A", 2022, "Kim Park", "add", "AC"),
                            ("A", 2022, "Bo Ray", "title", "DBO"))).live.set_index("name")
    assert live.loc["Jane Doe", "title_norm"] == "HC" and live.loc["Ann Lee", "title_norm"] == "Other"
    assert live.loc["Kim Park", "title_norm"] == "AC" and live.loc["Kim Park", "provenance"] == "manual"
    assert live.loc["Bo Ray", "title_norm"] == "DBO" and live["override"].sum() == 4


# --- regression tests for the review findings ---------------------------------

def test_two_overrides_for_one_missing_person_make_one_row():
    """add + hc for the same unlisted person must not create duplicate (team, season, name) rows."""
    from app.staff_integrity import apply_overrides

    raw = _staff([("A", 2022, "Ann Lee", "HC")]).assign(provenance="page", inferred=False, override=False)
    out, _ = apply_overrides(raw, _ov(("A", 2022, "Jane Doe", "add", "AC"), ("A", 2022, "Jane Doe", "hc", "HC")))
    assert (out["name"] == "Jane Doe").sum() == 1


def test_several_overrides_in_one_team_season_all_apply():
    raw = _staff([("A", 2022, "Kim Park", "Other"), ("A", 2022, "Lee Wong", "Other"),
                  ("A", 2022, "Bad One", "HC"), ("A", 2022, "Bad Two", "HC"), ("A", 2022, "Real Head", "HC")])
    res = resolve(raw, _ov(("A", 2022, "Kim Park", "title", "AC"), ("A", 2022, "Lee Wong", "title", "AC"),
                           ("A", 2022, "Bad One", "remove", None), ("A", 2022, "Bad Two", "remove", None)))
    live = res.live.set_index("name")
    assert live.loc[["Kim Park", "Lee Wong"], "title_norm"].tolist() == ["AC", "AC"]
    assert {"Bad One", "Bad Two"} == set(res.excluded.query("reason == 'removed'")["name"])
    assert list(live.index[live["title_norm"] == "HC"]) == ["Real Head"]


def test_staff_override_routing_and_validation():
    from app.quality import STAFF_ENTITY_TYPES, parse_staff_override

    assert "team_season" in STAFF_ENTITY_TYPES  # coach_staff issues are filed as team_season
    o = parse_staff_override("T1:2024", "title", "Kim Park|AC")
    assert o == {"team_id": "T1", "season_year": 2024, "name": "Kim Park", "action": "title", "title_norm": "AC"}
    assert parse_staff_override("T1:2024", "HC", "Jane Doe")["title_norm"] == "HC"
    for bad in [("T1", "hc", "X"), ("T1:2024", "promote", "X"), ("T1:2024", "add", "X|Coach"), ("T1:2024", "hc", "")]:
        with pytest.raises(ValueError):
            parse_staff_override(*bad)


def test_resolve_is_pure_and_repeatable():
    """The build must not feed its own output back in: raw stays untouched, two runs agree."""
    raw = _staff([("A", 2022, "Hank Head", "HC"), ("A", 2023, "Hank Head", "Other"), ("A", 2024, "Hank Head", "HC")])
    before = raw.copy()
    a, b = resolve(raw).live, resolve(raw).live
    pd.testing.assert_frame_equal(raw, before)
    pd.testing.assert_frame_equal(a, b)
    assert a.query("season_year == 2023")["inferred"].all()


def test_override_protects_listing_from_stale_rule():
    # X really moved A -> B for 2025, but A's 2025 snapshot still lists her: the heuristic would keep A
    raw = _staff([("A", 2024, "X Coach", "HC"), ("A", 2025, "X Coach", "HC"), ("B", 2025, "X Coach", "AC")])
    res = resolve(raw, _ov(("B", 2025, "X Coach", "hc", "HC")))
    assert res.live.query("team_id == 'B' and season_year == 2025")["title_norm"].tolist() == ["HC"]
    assert ("A", 2025, "stale") in set(res.excluded[["team_id", "season_year", "reason"]].itertuples(index=False, name=None))


def test_inferred_rows_do_not_inherit_override():
    raw = _staff([("A", 2022, "Hank Head", "HC"), ("A", 2024, "Hank Head", "HC")])
    live = resolve(raw, _ov(("A", 2022, "Hank Head", "hc", "HC"))).live
    gap = live.query("season_year == 2023").iloc[0]
    assert gap["inferred"] and not gap["override"]
    ss = season_confidence(live.assign(coach_id="c-hank"), resolve(raw).excluded, set()).set_index("season_year")
    assert "manually corrected" not in (ss.loc[2023, "flags"] or "") and ss.loc[2023, "confidence"] < 60


def test_confidence_flags():
    raw = _staff([("A", 2022, "Hank Head", "HC"), ("A", 2022, "Amy Asst", "AC"),
                  ("A", 2023, "Blip Boss", "HC"), ("A", 2023, "Amy Asst", "AC"),
                  ("A", 2024, "Hank Head", "HC"), ("A", 2024, "Amy Asst", "AC")])
    res = resolve(raw)
    ss = season_confidence(assign_ids(res.live), res.excluded, {("A", 2025)}).set_index("season_year")
    assert ss.loc[2023, "confidence"] < ss.loc[2022, "confidence"]
    assert "differs" in ss.loc[2023, "flags"] and ss.loc[2025, "confidence"] == 0


def test_roster_url_falls_back_to_domain():
    from app.etl.ingest_rosters import _fetch_staff_page, roster_url_for

    assert roster_url_for({"roster_url": "", "domain": "x.edu"}) == "https://x.edu/sports/womens-basketball/roster"
    assert roster_url_for({"roster_url": "", "domain": ""}) == ""
    # no URL at all: "couldn't look" (None), so fetch_missing doesn't remember a miss
    assert _fetch_staff_page(None, {"team_id": "no-such-team"}, 2022, "") is None


# ---- completeness: support staff, merged pages, season guard --------------------------------------------------

def test_sidearm_nuxt_keeps_support_staff_listed_beside_the_coaches(monkeypatch):
    from app.sources.rosters import coaches as c

    person = lambda f, last, t, i: {"firstName": f, "lastName": last, "title": t, "staffId": i}  # noqa: E731
    page_data = {"coaches": [person("Kim", "Barnes Arico", "Head Coach", 1), person("Sean", "Bair", "Assistant Coach/General Manager", 2)],
                 "support": [person("Amy", "Mulligan", "Director of Operations", 3), person("Dillon", "Carson", "Director of Video and Analytics", 4)],
                 "nav": {"staff": [{"title": "Staff Directory", "url": "/staff"}]}}  # a menu named "staff" is not people
    monkeypatch.setattr(c.nuxt, "payload", lambda html: [1])
    monkeypatch.setattr(c.nuxt, "decode", lambda flat: page_data)
    rows, kind = parse_coaches("<html></html>")
    assert kind == "nuxt"
    assert [(r["name"], r["title_norm"]) for r in rows] == [("Kim Barnes Arico", "HC"), ("Sean Bair", "AC"),
                                                            ("Amy Mulligan", "DBO"), ("Dillon Carson", "Video")]


def test_staff_rows_merges_coaches_page_and_roster_page(tmp_path, monkeypatch):
    from app.etl import ingest_rosters as ir

    monkeypatch.setattr(ir, "RAW", tmp_path)
    (tmp_path / "t1").mkdir()
    (tmp_path / "t1" / "2026.html").write_text("ROSTER")
    (tmp_path / "t1" / "2026.coaches.html").write_text("COACHES")
    row = lambda n, t: {"name": n, "title": t, "title_norm": t, "image_url": None, "bio_url": None}  # noqa: E731
    pages = {"COACHES": [row("Head Person", "HC"), row("Asst One", "AC"), row("Asst Two", "AC"), row("Ops Person", "DBO")],
             "ROSTER": [row("Head  Person", "HC"), row("Roster Only", "AC")]}
    monkeypatch.setattr(ir, "parse_coaches", lambda html: (pages[html], "nuxt"))
    for f in ("2026.html", "2026.coaches.html"):  # the same two pages for the current season
        (tmp_path / "t1" / f.replace("2026", str(ir.CURRENT))).write_text((tmp_path / "t1" / f).read_text())
    rows, kind = ir.staff_rows("t1", ir.CURRENT, {"url": "https://x.edu/roster"})
    assert [r["name"] for r in rows] == ["Head Person", "Asst One", "Asst Two", "Ops Person", "Roster Only"] and kind == "nuxt"
    assert [r["sort_order"] for r in rows] == [0, 1, 2, 3, 4]
    # a past season trusts its coaches page alone: today's roster page for an old season can list later hires
    past, _ = ir.staff_rows("t1", 2026, {"url": "https://x.edu/roster"})
    assert [r["name"] for r in past] == ["Head Person", "Asst One", "Asst Two", "Ops Person"]
    pages["COACHES"] = [row("Head Person", "HC"), row("Ops Person", "DBO")]  # a thin archived page gets merged instead
    assert [r["name"] for r in ir.staff_rows("t1", 2026, {})[0]] == ["Head Person", "Ops Person", "Roster Only"]
    (tmp_path / "t1" / "2026.coaches.html").unlink()
    assert [r["name"] for r in ir.staff_rows("t1", 2026, {})[0]] == ["Head  Person", "Roster Only"]  # fallback


def test_a_season_coaches_page_must_name_its_season():
    from app.etl.ingest_rosters import _season_page_is

    assert _season_page_is("<head><title>2024-25 Women&#x27;s Basketball Coaches - Michigan</title></head>", 2025)
    assert not _season_page_is("<title>2026-27 Women's Basketball Coaches</title>", 2025)  # the site ignored the season
    assert not _season_page_is("<html>no title</html>", 2025)


def test_head_coach_sorts_first_and_coaching_rank_wins_over_a_second_duty(monkeypatch):
    from app.sources.rosters import coaches as c

    e = lambda t, order, first, pos: {"type": t, "order": order, "roster_id": 1, "position": pos,  # noqa: E731
                                      "staff_member": {"first_name": first, "last_name": "X"}}
    data = [e("support_staff", 1, "Gm", "General Manager"), e("coach", 0, "Head", "Head Coach"),
            e("coach", 2, "Vid", "Assistant Coach/Video Coordinator"), e("support_staff", 13, "Perf", "Director of Athletic Performance")]
    monkeypatch.setattr(c.nuxt, "payload", lambda html: [1])
    monkeypatch.setattr(c.nuxt, "decode", lambda flat: data)
    rows, _ = parse_coaches("<html></html>")
    assert [(r["first"], r["title_norm"]) for r in rows] == [("Head", "HC"), ("Vid", "AC"), ("Gm", "DPD"), ("Perf", "Strength")]
    assert norm_title("Assistant Strength Coach")[0] == "Strength" and norm_title("Associate Head Coach")[0] == "AHC"
