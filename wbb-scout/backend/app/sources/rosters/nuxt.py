"""Current SIDEARM sites (Nuxt 3): roster data sits in <script id="__NUXT_DATA__">, a devalue payload.

devalue flattens the object graph into one JSON array; every value inside an object/array is an
index into that array. Negative indices are sentinels (-1 undefined, -2 hole, -3 NaN, ...), and
`["Reactive", i]`-style arrays wrap Vue refs / Sets / Maps / Dates.
"""

from __future__ import annotations

import json
import re
import sys

_PAYLOAD = re.compile(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
_SENTINEL = {-1: None, -2: None, -3: None, -4: None, -5: None, -6: 0}
_WRAPPERS = {"Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "EmptyShallowRef", "NuxtError",
             "Island", "Date", "RegExp", "BigInt", "Object", "null"}


def payload(html: str) -> list | None:
    m = _PAYLOAD.search(html)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None


def decode(flat: list):
    """Rebuild the object graph (shared references stay shared; cycles are cut to None)."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    memo: dict[int, object] = {}
    busy: set[int] = set()

    def h(i):
        if not isinstance(i, int):
            return i
        if i < 0:
            return _SENTINEL.get(i)
        if i in memo:
            return memo[i]
        if i in busy or i >= len(flat):
            return None
        busy.add(i)
        v = flat[i]
        if isinstance(v, dict):
            out: object = {k: h(x) for k, x in v.items()}
        elif isinstance(v, list):
            if v and isinstance(v[0], str) and (v[0] in _WRAPPERS or v[0] in ("Set", "Map")):
                tag, rest = v[0], v[1:]
                if tag == "Set":
                    out = [h(x) for x in rest]
                elif tag == "Map":
                    out = {str(h(rest[j])): h(rest[j + 1]) for j in range(0, len(rest) - 1, 2)}
                elif tag in ("Date", "RegExp", "BigInt"):
                    out = rest[0] if rest else None
                else:
                    out = h(rest[0]) if rest else None
            else:
                out = [h(x) for x in v]
        else:
            out = v
        busy.discard(i)
        memo[i] = out
        return out

    return h(0)


def _walk(o, seen: set[int]):
    if isinstance(o, (dict, list)):
        if id(o) in seen:
            return
        seen.add(id(o))
        yield o
        for x in (o.values() if isinstance(o, dict) else o):
            yield from _walk(x, seen)


def _txt(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, dict):  # e.g. {"title": "..."} for school objects
        v = v.get("title") or v.get("name")
    s = str(v).strip() if v is not None else ""
    return s or None


def _num(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_wmt(root) -> tuple[list[dict], str | None]:
    """WMT Digital sites (also Nuxt): roster entries are {player: {...}, class_level: {name}, roster: {season}}."""
    entries = [o for o in _walk(root, set()) if isinstance(o, dict) and isinstance(o.get("player"), dict)
               and "class_level" in o and ("first_name" in o["player"] or "full_name" in o["player"])]
    if not entries:
        return [], None
    # the page's own roster: the one with the most entries
    by_roster: dict = {}
    for e in entries:
        r = e.get("roster") if isinstance(e.get("roster"), dict) else {}
        by_roster.setdefault(r.get("id"), (r, []))[1].append(e)
    roster, entries = max(by_roster.values(), key=lambda x: len(x[1]))
    season = roster.get("season")
    season = _txt(season.get("name")) if isinstance(season, dict) else _txt(season)
    out, seen = [], set()
    for e in entries:
        p = e["player"]
        key = e.get("player_id") or p.get("id")
        if key in seen:
            continue
        seen.add(key)
        ft = _num(e.get("height_feet") or p.get("height_feet"))
        inch = _num(e.get("height_inches") if e.get("height_feet") else p.get("height_inches"))
        pos = e.get("player_position") or p.get("player_position")
        cl = e.get("class_level")
        out.append({
            "name": _txt(p.get("full_name")) or " ".join(x for x in (_txt(p.get("first_name")), _txt(p.get("last_name"))) if x),
            "number": _txt(e.get("jersey_number_label") or e.get("jersey_number") or p.get("jersey_number_label")),
            "position": _txt(pos.get("abbreviation") or pos.get("name")) if isinstance(pos, dict) else _txt(pos),
            "height_in": ft * 12 + (inch or 0) if ft else None,
            "weight": _num(e.get("weight") or p.get("weight")),
            "academic_year_raw": (_txt(cl.get("abbreviation")) or _txt(cl.get("name"))) if isinstance(cl, dict) else _txt(cl),
            "hometown": _txt(p.get("hometown")),
            "high_school": _txt(p.get("high_school")),
            "previous_school": _txt(p.get("previous_school")),
            "site_player_id": _txt(key),
        })
    return out, season


def parse(html: str) -> tuple[list[dict], str | None]:
    """(players, season title) from a Nuxt roster page (SIDEARM or WMT); ([], None) if not one."""
    flat = payload(html)
    if not flat:
        return [], None
    root = decode(flat)
    wmt = parse_wmt(root)
    if wmt[0]:
        return wmt
    rosters = [o for o in _walk(root, set()) if isinstance(o, dict) and isinstance(o.get("players"), list)
               and any(isinstance(p, dict) and "rosterPlayerId" in p for p in o["players"])]
    season = None
    players_src: list[dict] = []
    if rosters:
        r = max(rosters, key=lambda r: len(r["players"]))
        s = r.get("season")
        season = _txt(s.get("title") or s.get("name")) if isinstance(s, dict) else _txt(s)
        season = season or _txt(r.get("displayTitle"))
        players_src = [p for p in r["players"] if isinstance(p, dict)]
    out, seen = [], set()
    for p in players_src:
        if not (p.get("firstName") or p.get("lastName")):
            continue
        key = p.get("rosterPlayerId") or (p.get("firstName"), p.get("lastName"))
        if key in seen:
            continue
        seen.add(key)
        ft, inch = _num(p.get("heightFeet")), _num(p.get("heightInches"))
        out.append({
            "name": " ".join(x for x in (_txt(p.get("firstName")), _txt(p.get("lastName"))) if x),
            "number": _txt(p.get("jerseyNumber")),
            "position": _txt(p.get("positionShort")) or _txt(p.get("positionLong")),
            "height_in": ft * 12 + (inch or 0) if ft else None,
            "weight": _num(p.get("weight")),
            "academic_year_raw": _txt(p.get("academicYearShort")) or _txt(p.get("academicYearLong")),
            "hometown": _txt(p.get("hometown")),
            "high_school": _txt(p.get("highSchool")),
            "previous_school": _txt(p.get("previousSchool")),
            "site_player_id": _txt(p.get("rosterPlayerId")),
        })
    return out, season
