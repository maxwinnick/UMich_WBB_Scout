"""Fallback for non-SIDEARM sites (PrestoSports, WMT, custom): the roster <table> whose header has a
name column and a class/year column. Also covers SIDEARM's "table view" (`table.sidearm-table`)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from app.sources.rosters.common import clean, height_in, season_title

COLS = {  # header text (lowercased, punctuation stripped) -> field; first match wins
    "number": ("no", "#", "num", "number", "jersey"),
    "name": ("name", "full name", "player"),
    "position": ("pos", "position"),
    "height": ("ht", "height"),
    "weight": ("wt", "weight"),
    "academic_year_raw": ("cl", "class", "yr", "year", "academic year", "elig", "eligibility", "acad yr"),
    "hometown": ("hometown", "home town", "hometown high school", "hometown previous school",
                 "hometown last school"),
    "high_school": ("high school", "hs", "high school previous school", "last school", "previous school high school"),
    "previous_school": ("previous school", "prev school", "former school", "college"),
}


def _key(h: str) -> str:
    return re.sub(r"[^a-z# ]", "", h.lower()).strip()


def _columns(headers: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, h in enumerate(headers):
        k = _key(h)
        for field, keys in COLS.items():
            if field not in out and (k in keys or (field == "hometown" and k.startswith("hometown"))):
                out[field] = i
                break
    return out


def parse(html: str, soup: BeautifulSoup | None = None) -> tuple[list[dict], str | None]:
    soup = soup or BeautifulSoup(html, "lxml")
    best: list[dict] = []
    for table in soup.find_all("table"):
        # PrestoSports: mobile-only "Pos.:" labels and a print-only copy of each name live inside the cells
        for x in table.select(".label, [inert], .d-print-block"):
            x.decompose()
        rows = table.find_all("tr")
        if len(rows) < 4:
            continue
        head = [clean(c.get_text(" ")) or "" for c in rows[0].find_all(["th", "td"])]
        cols = _columns(head)
        if "name" not in cols or "academic_year_raw" not in cols:
            continue
        out = []
        for tr in rows[1:]:
            cells = tr.find_all(["td", "th"])
            if len(cells) < len(cols):
                continue
            def g(f: str, cols=cols, cells=cells) -> str | None:
                i = cols.get(f)
                return clean(cells[i].get_text(" ")) if i is not None and i < len(cells) else None
            a = cells[cols["name"]].find("a", href=True)
            name = clean(a.get_text(" ")) if a and clean(a.get_text(" ")) else g("name")
            if not name or name.lower() in ("name", "coaches"):
                continue
            hometown, hs = g("hometown"), g("high_school")
            if hometown and "/" in hometown and not hs:  # "City, ST / High School" combined column
                hometown, hs = (clean(x) for x in hometown.split("/", 1))
            pid = re.search(r"/(\d+)(?:\?|$)", a["href"]) if a else None
            out.append({
                "name": re.sub(r"\s+", " ", name), "number": g("number"), "position": g("position"),
                "height_in": height_in(g("height")), "weight": int(w) if (w := (g("weight") or "").split(" ")[0]).isdigit() else None,
                "academic_year_raw": g("academic_year_raw"), "hometown": hometown, "high_school": hs,
                "previous_school": g("previous_school"), "site_player_id": pid.group(1) if pid else None,
            })
        if len(out) > len(best):
            best = out
    return best, season_title(soup)
