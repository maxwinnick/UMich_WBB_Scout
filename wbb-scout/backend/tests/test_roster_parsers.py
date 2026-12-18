"""Roster parsers against trimmed real pages (tests/fixtures/rosters)."""

import gzip
from pathlib import Path

import pytest

from app.sources.rosters import parse, season_year_of
from app.sources.rosters.common import academic_year, height_in
from app.sources.rosters.nuxt import decode

FIX = Path(__file__).parent / "fixtures" / "rosters"


def page(name: str) -> str:
    p = FIX / name
    return gzip.open(p, "rt").read() if p.suffix == ".gz" else p.read_text()


def by_name(players):
    return {p["name"]: p for p in players}


def test_sidearm_nuxt_michigan():
    players, season, kind = parse(page("sidearm_nuxt_michigan_2021-22.html.gz"))
    assert kind == "nuxt" and season == "2021-22" and season_year_of(season) == 2022
    assert len(players) == 15
    naz = by_name(players)["Naz Hillmon"]
    assert naz["number"] == "00" and naz["height_in"] == 74 and naz["class_code"] == "Sr"
    assert naz["hometown"] == "Cleveland, Ohio" and naz["high_school"] == "Gilmour Academy"


def test_wmt_nuxt_iowa():
    players, season, kind = parse(page("wmt_nuxt_iowa_2021-22.html.gz"))
    assert kind == "nuxt" and season == "2021-22"
    cc = by_name(players)["Caitlin Clark"]
    assert cc["number"] == "22" and cc["class_code"] == "So" and cc["height_in"] == 72


def test_sidearm_legacy_rutgers():
    players, season, kind = parse(page("sidearm_legacy_rutgers_2019-20.html"))
    assert kind == "legacy" and season == "2019-20" and len(players) == 13
    am = by_name(players)["Alexis Morris"]
    assert (am["number"], am["position"], am["height_in"]) == ("0", "G", 66)
    assert am["academic_year_raw"] == "R-So." and am["class_code"] == "So" and am["redshirt"] is True


def test_embedded_json_bradley():
    players, season, kind = parse(page("sidearm_embedded_bradley_2026-27.html.gz"))
    assert kind == "embedded" and season == "2026-27" and len(players) >= 10
    p = by_name(players)["Amani Abuhatab"]
    assert p["class_code"] == "Sr" and p["previous_school"] == "Mercy University" and p["height_in"] == 66


def test_presto_table_tennessee_tech():
    players, season, kind = parse(page("presto_table_tennessee_tech_2023-24.html"))
    assert kind == "table" and season == "2023-24" and len(players) >= 10
    assert all(p["class_code"] for p in players)
    cc = by_name(players)["Cayla Cowart"]  # no doubled print-only name, no "Pos.:" label in values
    assert cc["number"] == "1" and cc["position"] == "G" and cc["height_in"] == 69
    assert not any((p["hometown"] or "").lower().startswith("hometown") for p in players)


@pytest.mark.parametrize("raw,code,red", [
    ("R-So.", "So", True), ("Redshirt Sophomore", "So", True), ("RS-Jr.", "Jr", True), ("Gr.", "Gr", False),
    ("Graduate Student", "Gr", False), ("5th", "Gr", False), ("Fifth Year Senior", "Gr", False),
    ("3rd", "Jr", False), ("2nd year", "So", False), ("Fourth Year", "Sr", False), ("First-Year", "Fr", False),
    ("Fr.", "Fr", False), ("HS", None, False), (None, None, False),
])
def test_academic_year(raw, code, red):
    assert academic_year(raw) == (code, red)


def test_height():
    assert height_in("5'6\"") == 66 and height_in("6-2") == 74 and height_in("6' 0''") == 72 and height_in("") is None


def test_devalue_references_and_wrappers():
    flat = [{"a": 1, "b": 2, "c": 4}, ["Reactive", 3], ["ShallowRef", -1], "x", [1, 3]]
    assert decode(flat) == {"a": "x", "b": None, "c": ["x", "x"]}
