"""Club-program name matching for grassroots circuits (Nike EYBL, Adidas 3SSB, Under Armour).

Circuit stats themselves come from Synergy (`app.pathways`); this module only decides whether two team names are the
same club program, which the data-quality checks use to compare ESPN's AAU program with a player's Synergy career.
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz


def program_key(s: str | None) -> str:
    """Club program name without age group / circuit suffixes, normalized."""
    s = (s or "").lower()
    s = re.sub(r"\b(1[3-7]u|\d{4}|3ssb|uaa|eybl|girls|elite\s*\d+u)\b", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def same_program(a: str | None, b: str | None) -> bool:
    a, b = program_key(a), program_key(b)
    return bool(a and b) and (fuzz.token_set_ratio(a, b) >= 85 or fuzz.partial_ratio(a, b) >= 90)
