"""Entity resolution: link ESPN recruits / portal entries to Synergy player ids.

There is no shared id, so we block on (first college season ~ class_year+1,
committed school ~ team) and then fuzzy-match names. Anything below
AUTO_ACCEPT goes to a review queue rather than being silently linked.
"""

from __future__ import annotations

import re
import unicodedata

import pandas as pd
from rapidfuzz import fuzz, process

AUTO_ACCEPT = 92
REVIEW = 80

SUFFIXES = re.compile(r"\b(jr|sr|ii|iii|iv)\.?$")


def norm_name(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s if isinstance(s, str) else "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z\s'-]", "", s)
    return SUFFIXES.sub("", s).replace("'", "").replace("-", " ").strip()


# ESPN short names -> words that appear in Synergy's full team names
SCHOOL_ALIASES = {
    # (Synergy keeps LSU / USC / TCU / UCLA as-is)
    "uconn": "connecticut", "ole miss": "mississippi", "smu": "southern methodist", "byu": "brigham young",
    "unc": "north carolina tar heels", "nc st": "north carolina st", "ucf": "central florida",
    "vcu": "virginia commonwealth", "unlv": "nevada las vegas", "utep": "texas el paso",
    "fiu": "florida international", "pitt": "pittsburgh", "miami": "miami fl", "texas": "texas austin",
    "cal": "california golden", "uc irvine": "california irvine",
}


def norm_school(s: str | None) -> str:
    s = s.lower() if isinstance(s, str) else ""
    for a, b in [("university of ", ""), ("univ.", ""), (" university", ""), ("state", "st"), ("&", "and"), ("-", " ")]:
        s = s.replace(a, b)
    s = re.sub(r"[^a-z ]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return SCHOOL_ALIASES.get(s, s)


def same_school(espn: str, synergy_team: str) -> bool:
    return bool(espn) and fuzz.partial_ratio(espn, synergy_team) >= 88


def match_recruits(recruits: pd.DataFrame, player_seasons: pd.DataFrame) -> pd.DataFrame:
    """Return recruits with synergy_player_id + match_score (+ needs_review flag).

    Candidates: any Synergy player-season in the recruit's first two college years.
    If a candidate is at the committed school, the name bar is REVIEW (80);
    otherwise (decommit, school-name mismatch) the bar is a near-exact 95.
    """
    ps = player_seasons.copy()
    ps["n_name"] = ps["name"].map(norm_name)
    ps["n_team"] = ps["team_name"].map(norm_school)

    out = recruits.copy()
    out["synergy_player_id"], out["match_score"] = None, None
    for i, r in out.iterrows():
        cand = ps[ps["season_year"].between(r.class_year + 1, r.class_year + 2)].drop_duplicates("player_id")
        if cand.empty:
            continue
        name = norm_name(r["name"])
        school = norm_school(r.get("committed_school"))
        at_school = cand[cand["n_team"].map(lambda t: same_school(school, t))]
        for pool, bar in ((at_school, REVIEW), (cand, 95)):
            if pool.empty:
                continue
            hit = process.extractOne(name, pool["n_name"], scorer=fuzz.token_sort_ratio)
            if hit and hit[1] >= bar:
                out.at[i, "synergy_player_id"] = pool.loc[hit[2], "player_id"]  # hit[2] is the index label
                out.at[i, "match_score"] = hit[1]
                break
    out["needs_review"] = out["match_score"].fillna(0).between(REVIEW, AUTO_ACCEPT - 0.001)
    return out
