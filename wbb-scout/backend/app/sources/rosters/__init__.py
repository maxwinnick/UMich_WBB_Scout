"""Official athletic-department roster pages -> player rows.

`parse(html)` tries, in order: the Nuxt payload (current SIDEARM and WMT sites), JSON embedded by
SIDEARM's Vue template, legacy SIDEARM markup
(older Wayback snapshots), then any roster-looking <table>. Each row gets `class_code`
(Fr/So/Jr/Sr/Gr) and `redshirt` derived from the raw academic-year label.
"""

from __future__ import annotations

from bs4 import BeautifulSoup

from app.sources.rosters import embedded, generic, legacy, nuxt
from app.sources.rosters.common import academic_year, season_year_of


def parse(html: str) -> tuple[list[dict], str | None, str]:
    """(players, season title like '2019-20' or None, parser name)."""
    players, season, kind = nuxt.parse(html) + ("nuxt",)
    if not players:
        players, season = embedded.parse(html)
        kind = "embedded"
    if not players:
        soup = BeautifulSoup(html, "lxml")
        players, season = legacy.parse(html, soup)
        kind = "legacy"
        if not players:
            players, season = generic.parse(html, soup)
            kind = "table"
    for p in players:
        p["class_code"], p["redshirt"] = academic_year(p.get("academic_year_raw"))
    players = [p for p in players if p.get("class_code") or p.get("number") or p.get("position")]
    return players, season, kind if players else "none"


__all__ = ["parse", "season_year_of"]
