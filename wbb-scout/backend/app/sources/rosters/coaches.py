"""Coaching staff from official roster / coaches pages.

`parse_coaches(html)` tries, in order: the Nuxt payload (SIDEARM `coaches[]` with camelCase keys, WMT
roster-staff entries with `staff_member` + `position`), SIDEARM's embedded `"coaches":[...]` JSON,
legacy SIDEARM markup (`.sidearm-roster-coach`, `.sidearm-coaches` tables) and finally any table
section headed "Coaches" / "Coaching Staff". Each row gets `title_norm` and `is_recruiting`.
"""

from __future__ import annotations

import html
import json
import re

from bs4 import BeautifulSoup

from app.sources.rosters import nuxt
from app.sources.rosters.common import clean
from app.sources.rosters.nuxt import _txt

TITLE_ORDER = ["HC", "AHC", "AC", "DBO", "DPD", "Video", "GA", "Strength", "Trainer", "Other"]

_RULES: list[tuple[str, re.Pattern]] = [
    ("Strength", re.compile(r"strength|conditioning|performance", re.IGNORECASE)),
    ("Trainer", re.compile(r"athletic trainer|\btrainer\b|sports medicine", re.IGNORECASE)),
    ("GA", re.compile(r"graduate (assistant|manager)|\bg\.?a\.?\b|student assistant coach", re.IGNORECASE)),
    ("Video", re.compile(r"video|analytics|analyst", re.IGNORECASE)),
    ("AHC", re.compile(r"(assoc(iate|\.)?|assistant)\s*head\s*coach", re.IGNORECASE)),
    ("AC", re.compile(r"assistant\b.*\bcoach|asst\.?\b.*\bcoach|associate coach", re.IGNORECASE)),
    ("HC", re.compile(r"\bhead\b.*\bcoach", re.IGNORECASE)),
    ("DPD", re.compile(r"player (development|personnel|engagement)|player relations|recruiting (director|coordinator)|"
                       r"director of recruiting|chief of staff|general manager|personnel|student-athlete development", re.IGNORECASE)),
    ("DBO", re.compile(r"basketball operations|director of operations|\bdbo\b|operations", re.IGNORECASE)),
]
_AC_LEAD = re.compile(r"^(assistant|asst\.?)\s+coach\b", re.IGNORECASE)
_AHC_LEAD = re.compile(r"^(assoc(iate|\.)?|assistant)\s*head\s*coach", re.IGNORECASE)
_RECRUIT = re.compile(r"recruit", re.IGNORECASE)
_HC_ALT = re.compile(r"(^|\s)director of$|coaching chair|^(the )?coach$|^(the )?head$", re.IGNORECASE)
_NOISE = re.compile(r"wom[ae]n[’'`]?s|womens|basketball|\bwbb\b", re.IGNORECASE)
# "Special Assistant to the Head Coach" etc. are support roles, not head/assistant coaches
_TO_HC = re.compile(r"(special |administrative |executive |student |program )*assistant to (the )?head coach", re.IGNORECASE)
_NOT_STAFF = re.compile(r"^(manager|student manager|team manager)s?$", re.IGNORECASE)


def norm_title(title: str | None) -> tuple[str, bool]:
    """('HC'|'AHC'|... , is_recruiting) for a raw title as printed on the site."""
    t = (title or "").strip()
    if not t:
        return "Other", False
    t = html.unescape(t)
    rec = bool(_RECRUIT.search(t))
    t = re.sub(r"\s+", " ", _NOISE.sub(" ", t)).strip()
    t = _TO_HC.sub(" ", t).strip()
    # endowed head-coach titles: "The Setsuko Ishiyama Director of Women's Basketball", "... Coaching Chair for
    # Women's Basketball", or just "Women's Basketball Coach" (nothing left once the sport words are removed)
    if _HC_ALT.search(t):
        return "HC", rec
    # a title that leads with a coaching rank is that rank, whatever duty follows the slash
    # ("Assistant Coach/Video Coordinator" is an assistant coach, not video staff)
    if not _AHC_LEAD.search(t) and _AC_LEAD.search(t):
        return "AC", rec
    # order matters: Associate Head Coach before Head Coach; support roles before coaching titles
    for code, rx in _RULES:
        if rx.search(t):
            return code, rec
    return "Other", rec


def _img(v) -> str | None:
    if isinstance(v, dict):
        for k in ("absoluteUrl", "url", "fullpath", "src"):
            if v.get(k):
                return str(v[k])
        if v.get("path") and v.get("filename"):
            return f"{v['path'].rstrip('/')}/{v['filename']}"
    return _txt(v) if isinstance(v, str) else None


def _row(first, last, title, email=None, phone=None, image=None, bio_url=None, sid=None, full=None) -> dict | None:
    first, last = _txt(first), _txt(last)
    name = " ".join(x for x in (first, last) if x) or _txt(full)
    if not name:
        return None
    title = clean(html.unescape(_txt(title) or "")) or None
    code, rec = norm_title(title)
    email = _txt(email)
    phone = _txt(phone)
    if phone and "@" in phone:  # some SIDEARM sites put the email in the phone field
        phone = None
    name = re.sub(r"\s+['’‘]\d{2}$", "", re.sub(r"\s+", " ", html.unescape(name))).strip()  # "Jane Doe '05"
    if not re.search(r"[A-Za-z]{2}", name):
        return None  # a player-table row misread as staff ("1" / "LYRIQ Mastin")
    if name.lower() in ("name", "full name", "coach", "staff", "title", "position"):
        return None  # a table's header row, not a person
    return {"name": name, "first": first, "last": last, "title": title, "title_norm": code,
            "is_recruiting": rec, "email": email if email and "@" in email else None, "phone": phone,
            "image_url": _img(image), "bio_url": _txt(bio_url), "site_staff_id": _txt(sid)}


def _from_nuxt(html: str) -> list[dict]:
    flat = nuxt.payload(html)
    if not flat:
        return []
    root = nuxt.decode(flat)
    objs = [o for o in nuxt._walk(root, set()) if isinstance(o, dict)]
    out = []
    # WMT: roster-staff entries {staff_member:{...}, position, type:'coach', roster_id}
    wmt = [o for o in objs if "position" in o and ("staff_member" in o or o.get("type") in ("coach", "staff"))
           and ("first_name" in o or isinstance(o.get("staff_member"), dict))]
    if wmt:
        groups: dict = {}
        for o in wmt:
            groups.setdefault(o.get("roster_id"), []).append(o)
        best = max(groups.values(), key=len)
        # coaches before support staff, then the site's own order. `order` starts at 0 (the head coach), so it must
        # not be treated as "missing": that used to send the head coach to the bottom of the list.
        def _key(o: dict) -> tuple:
            n = nuxt._num(o.get("order"))
            return (o.get("type") != "coach", 999 if n is None else n)

        best.sort(key=_key)
        for o in best:
            sm = o.get("staff_member") if isinstance(o.get("staff_member"), dict) else o
            r = _row(sm.get("first_name"), sm.get("last_name"), o.get("position"), sm.get("email"), sm.get("phone"),
                     o.get("photo") or sm.get("master_photo"), o.get("relative_url"),
                     o.get("staff_member_id") or sm.get("id"), sm.get("full_name"))
            if r:
                out.append(r)
        return out
    # SIDEARM Nuxt: lists named `coaches` of {firstName,lastName,title,staffId}
    # ...and, beside it, `support` (operations, video, strength, graduate staff). Coaches first: page order.
    lists = [o[k] for k in ("coaches", "support", "supportStaff", "staff") for o in objs if isinstance(o.get(k), list)]
    cands = [x for lst in lists for x in lst if isinstance(x, dict) and ("firstName" in x or "lastName" in x)]
    if not cands:
        cands = [o for o in objs if "staffId" in o and ("firstName" in o or "lastName" in o) and "title" in o]
    for c in cands:
        r = _row(c.get("firstName"), c.get("lastName"), c.get("title"), c.get("email"), c.get("phone"),
                 c.get("image"), c.get("url"), c.get("staffId") or c.get("id"))
        if r:
            out.append(r)
    return out


def _from_embedded(html: str) -> list[dict]:
    out = []
    for m in re.finditer(r'"coaches"\s*:\s*\[', html):
        try:
            arr, _ = json.JSONDecoder().raw_decode(html, m.end() - 1)
        except ValueError:
            continue
        for c in arr if isinstance(arr, list) else []:
            if not isinstance(c, dict):
                continue
            r = _row(c.get("firstname") or c.get("first_name"), c.get("lastname") or c.get("last_name"),
                     c.get("title"), c.get("email"), c.get("phone"), c.get("image"), c.get("url"),
                     c.get("staff_id") or c.get("id"))
            if r:
                out.append(r)
        if out:
            break
    return out


def _from_legacy(soup: BeautifulSoup) -> list[dict]:
    out = []
    for li in soup.select(".sidearm-roster-coach"):
        nm = li.select_one(".sidearm-roster-coach-name") or li.select_one("a")
        tt = li.select_one(".sidearm-roster-coach-title")
        img = li.select_one("img")
        if nm:
            r = _row(None, None, tt.get_text(" ") if tt else None, image=img.get("src") if img else None,
                     full=clean(nm.get_text(" ")))
            if r:
                out.append(r)
    if out:
        return out
    # Tables: SIDEARM `.sidearm-coaches` table view, or a table whose header/caption says coaches/staff
    for table in soup.find_all("table"):
        cap = " ".join(clean(x.get_text(" ")) or "" for x in table.select("caption, thead"))
        prev = table.find_previous(["h2", "h3", "h4"])
        heading = (cap + " " + ((clean(prev.get_text(" ")) or "") if prev else "")).lower()
        if "sidearm-coaches" not in " ".join(table.get("class", [])) and not re.search(r"coach|staff", heading):
            continue
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        head = [(clean(c.get_text(" ")) or "").lower() for c in rows[0].find_all(["th", "td"])]
        if any(h.strip(".") in ("cl", "class", "yr", "year", "ht", "height", "no", "#") for h in head):
            continue  # a player table under a "staff" heading
        ni = next((i for i, h in enumerate(head) if "name" in h), 0)
        ti = next((i for i, h in enumerate(head) if "title" in h or "position" in h), 1)
        for tr in rows[1:]:
            cells = [clean(c.get_text(" ")) for c in tr.find_all(["td", "th"])]
            if len(cells) <= max(ni, ti) or not cells[ni] or _NOT_STAFF.match(cells[ti] or ""):
                continue
            r = _row(None, None, cells[ti], full=cells[ni])
            if r:
                out.append(r)
        if out:
            break
    return out


def parse_coaches(html: str, soup: BeautifulSoup | None = None) -> tuple[list[dict], str]:
    """(staff rows, parser name). Duplicate names keep the first (page order = seniority on most sites)."""
    rows, kind = _from_nuxt(html), "nuxt"
    if not rows:
        rows, kind = _from_embedded(html), "embedded"
    if not rows:
        rows, kind = _from_legacy(soup or BeautifulSoup(html, "lxml")), "legacy"
    out, seen = [], set()
    for r in rows:
        k = r["name"].lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out, kind if out else "none"
