"""Field normalization shared by the roster parsers."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

CLASS_WORDS = [  # checked in order: "graduate" before "sr" so "Gr./Sr." style labels stay graduate
    ("Gr", ("gr", "grad", "graduate", "gs", "5th", "fifth", "5th year", "6th", "sixth", "super", "rs-gr")),
    ("Sr", ("sr", "senior", "sen", "4th", "fourth")),
    ("Jr", ("jr", "junior", "jun", "3rd", "third")),
    ("So", ("so", "soph", "sophomore", "2nd", "second")),
    ("Fr", ("fr", "fy", "freshman", "first year", "first-year", "1st", "first")),
]
_REDSHIRT = re.compile(r"^\s*(redshirt[\s-]+|rs\b[-./]?\s*|r\s*[-./]?\s*(?=[a-z]))", re.IGNORECASE)


def clean(s: str | None) -> str | None:
    if s is None:
        return None
    s = re.sub(r"\s+", " ", str(s)).strip("  /|,")
    return s or None


def academic_year(raw: str | None) -> tuple[str | None, bool]:
    """("R-So.", ...) -> ("So", True); ("Graduate Student") -> ("Gr", False)."""
    if not raw:
        return None, False
    s = raw.strip().lower()
    red = bool(_REDSHIRT.match(s))
    s = _REDSHIRT.sub("", s).strip(" .")
    s = re.sub(r"[.\s]+", " ", s).strip()
    words = set(re.split(r"[ /-]", s)) | {s}
    for code, keys in CLASS_WORDS:
        if s in keys or any(w in keys for w in words) or any(s.startswith(k) for k in keys if len(k) > 3):
            return code, red
    return None, red


def height_in(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.search(r"(\d)\s*(?:'|’|-|ft|\s)\s*(\d{1,2})?", raw)
    if not m:
        return None
    ft, inch = int(m.group(1)), int(m.group(2) or 0)
    return ft * 12 + inch if 4 <= ft <= 7 and inch < 12 else None


def season_title(soup: BeautifulSoup) -> str | None:
    """'2019-20' from the page title / headings, when the page states its season."""
    texts = [soup.title.get_text(" ") if soup.title else ""]
    texts += [h.get_text(" ") for h in soup.select("h1, h2, .sidearm-roster-title, option[selected]")[:12]]
    for t in texts:
        m = re.search(r"\b(20\d{2})\s*[-–/]\s*(\d{2,4})\b", t or "")
        if m:
            return f"{m.group(1)}-{m.group(2)[-2:]}"
    return None


def season_year_of(title: str | None) -> int | None:
    """'2019-20' -> 2020 (spring year, the app's season_year)."""
    m = re.match(r"(20\d{2})-(\d{2})", title or "")
    return int(m.group(1)) + 1 if m else None
