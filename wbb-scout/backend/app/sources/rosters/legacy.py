"""Pre-Nuxt SIDEARM roster pages (most Wayback snapshots before ~2023): one
`li.sidearm-roster-player` per player with `sidearm-roster-player-*` spans."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from app.sources.rosters.common import clean, height_in, season_title


def _first(el: Tag, *classes: str) -> str | None:
    for c in classes:
        x = el.select_one(f".{c}")
        if x is not None:
            t = clean(x.get_text(" "))
            if t:
                return t
    return None


def _year(el: Tag) -> str | None:
    """Short form when both are shown ("R-So." beats "Redshirt Sophomore")."""
    vals = [clean(x.get_text(" ")) for x in el.select(".sidearm-roster-player-academic-year")]
    vals = [v for v in vals if v]
    return min(vals, key=len) if vals else None


def parse(html: str, soup: BeautifulSoup | None = None) -> tuple[list[dict], str | None]:
    soup = soup or BeautifulSoup(html, "lxml")
    items = soup.select("li.sidearm-roster-player") or soup.select(".sidearm-roster-player")
    out = []
    for li in items:
        first, last = _first(li, "sidearm-roster-player-first-name"), _first(li, "sidearm-roster-player-last-name")
        name = " ".join(x for x in (first, last) if x) if (first or last) else None
        if not name:
            a = li.select_one(".sidearm-roster-player-name a") or li.select_one(".sidearm-roster-player-name")
            name = clean(a.get_text(" ")) if a else None
        if not name:
            continue
        pos_el = li.select_one(".sidearm-roster-player-position")
        pos = _first(li, "sidearm-roster-player-position-short", "sidearm-roster-player-position-long")
        if not pos and pos_el is not None:
            b = pos_el.select_one(".text-bold") or pos_el
            pos = clean(b.find(string=True, recursive=False) or b.get_text(" ").split("\n")[0])
        href = (li.select_one("a[href*='/roster/']") or {}).get("href") if li.select_one("a[href*='/roster/']") else None
        pid = re.search(r"/(\d+)(?:\?|$)", href or "")
        out.append({
            "name": re.sub(r"\s+", " ", name),
            "number": _first(li, "sidearm-roster-player-jersey-number"),
            "position": pos,
            "height_in": height_in(_first(li, "sidearm-roster-player-height")),
            "weight": None,
            "academic_year_raw": _year(li),
            "hometown": _first(li, "sidearm-roster-player-hometown"),
            "high_school": _first(li, "sidearm-roster-player-highschool"),
            "previous_school": _first(li, "sidearm-roster-player-previous-school"),
            "site_player_id": pid.group(1) if pid else None,
        })
    return out, season_title(soup)
