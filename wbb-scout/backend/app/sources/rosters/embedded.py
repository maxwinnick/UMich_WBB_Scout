"""SIDEARM's Vue "roster list" template (no Nuxt): players are snake_case JSON objects embedded in a
<script>, e.g. {"first_name": ..., "academic_year_short": "Sr.", "height_feet": 5, ...}."""

from __future__ import annotations

import json
import re

from app.sources.rosters.nuxt import _num, _txt

_KEY = re.compile(r'"first_name"\s*:')
_DEC = json.JSONDecoder()


def _objects(html: str):
    starts = set()
    for m in _KEY.finditer(html):
        # walk back to the "{" that opens this object
        depth, i = 0, m.start()
        while i > 0 and m.start() - i < 4000:
            i -= 1
            c = html[i]
            if c == "}":
                depth += 1
            elif c == "{":
                if depth == 0:
                    break
                depth -= 1
        if html[i] == "{" and i not in starts:
            starts.add(i)
            try:
                obj, _ = _DEC.raw_decode(html, i)
            except ValueError:
                continue
            if isinstance(obj, dict):
                yield obj


def parse(html: str) -> tuple[list[dict], str | None]:
    out, seen = [], set()
    for p in _objects(html):
        if "academic_year_short" not in p and "academic_year_long" not in p:
            continue
        name = " ".join(x for x in (_txt(p.get("first_name")), _txt(p.get("last_name"))) if x)
        key = p.get("rp_id") or p.get("roster_player_id") or name
        if not name or key in seen:
            continue
        seen.add(key)
        ft, inch = _num(p.get("height_feet")), _num(p.get("height_inches"))
        out.append({
            "name": name, "number": _txt(p.get("jersey_number")),
            "position": _txt(p.get("position_short")) or _txt(p.get("position_long")),
            "height_in": ft * 12 + (inch or 0) if ft else None, "weight": _num(p.get("weight")),
            "academic_year_raw": _txt(p.get("academic_year_short")) or _txt(p.get("academic_year_long")),
            "hometown": _txt(p.get("hometown")), "high_school": _txt(p.get("highschool") or p.get("high_school")),
            "previous_school": _txt(p.get("previous_school")), "site_player_id": _txt(key),
        })
    m = re.search(r'"season"\s*:\s*\{[^{}]*"title"\s*:\s*"(20\d{2}-\d{2})', html) or \
        re.search(r"<title>[^<]*?(20\d{2}-\d{2})", html)
    return out, m.group(1) if m else None
