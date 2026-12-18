"""Staff-season integrity: turn raw staff listings into the staff the app shows, and score each season.

Pipeline (`resolve`), a pure function of the raw listings + manual overrides, so every build gives the
same answer and the raw table is never modified:

    raw official_staff
      -> apply_overrides   manual fixes (staff_overrides): remove / add / retitle / set head coach
      -> mark_stale        drop offseason edits (a coach on two schools' pages in one season)
      -> infer             missing head coach / one-season gap filled from neighbouring seasons
      = staff_resolved     (+ staff_excluded: what was dropped and why)

Why each step exists (failure modes of official athletics pages, the only source):
  * Staff edits land on the newest roster season: a coach hired after season y also appears on the new
    school's season-y page. When one name is on two schools' pages in one season, the real listing is the
    one that continues from the season before (or, failing that, the one that is not a brand-new arrival
    who only continues forward). Manually corrected rows always win.
  * Endowed or unusual head-coach titles, or pages without the head coach: the head coach is inferred
    only from the same person heading the program the season before or after.
  * No page for a season between two seasons with the same head coach: filled with the people on both
    neighbouring staffs. Never filled across a coaching change.

`season_confidence` then scores every team-season 0-100 with its reasons. The weights are an ordinal
heuristic (how much each failure mode should lower trust), not a fitted model; they rank seasons for
review, and every deduction is reported in `flags` so a reviewer sees exactly why.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from app.coaches import name_key

ON_COURT = ("HC", "AHC", "AC")
OVERRIDE_ACTIONS = ("hc", "add", "title", "remove")
_SNAPSHOT = re.compile(r"/web/(\d{8})")

# Confidence model: start from the source, deduct per failure mode (see module docstring).
BASE_SCORE = {"site": 92, "wayback": 80, "inferred": 45}
DEDUCT = {
    "no_hc": 40,             # no head coach listed at all
    "co_hc": 10,             # co-/interim head coaches
    "hc_inferred": 20,       # head coach inferred from neighbouring seasons
    "hc_blip": 35,           # head coach differs from both neighbours, which agree with each other
    "offseason_snapshot": 20,  # Wayback capture outside August..April of the season
    "stale_dropped": 5,      # a listing here was an offseason edit and was dropped
    "thin_staff": 15,        # fewer than 2 on-court coaches
}
BONUS_CONTINUITY = 5         # head coach matches a neighbouring season
MANUAL_FLOOR = 95            # a manually corrected season is trusted


@dataclass
class Resolution:
    live: pd.DataFrame       # resolved staff rows (one per person per team-season)
    excluded: pd.DataFrame   # team_id, season_year, name, reason ('stale' | 'removed')


def resolve(raw: pd.DataFrame, overrides: pd.DataFrame | None = None,
            protected_keys: set[tuple[str, int, str]] | None = None) -> Resolution:
    """Raw listings + overrides -> resolved staff. `protected_keys` (team, season, name), e.g. rows a
    coach_alias points at, are never marked stale."""
    df = raw.copy()
    df["provenance"] = "page"
    df["inferred"] = False
    df["override"] = False
    df, removed = apply_overrides(df, overrides)
    keys = list(zip(df["team_id"], df["season_year"], df["name"]))
    protected = df["override"] | pd.Series([k in (protected_keys or set()) for k in keys], index=df.index)
    stale = mark_stale(df, protected)
    live = infer(df[~stale])
    excluded = pd.concat([removed.assign(reason="removed"),
                          df.loc[stale, ["team_id", "season_year", "name"]].assign(reason="stale")], ignore_index=True)
    return Resolution(live.reset_index(drop=True), excluded)


# ---------------------------------------------------------------------------
# Manual overrides
# ---------------------------------------------------------------------------

def apply_overrides(df: pd.DataFrame, ov: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply staff_overrides rows (one per person per team-season). Returns (rows, removed listings).

    Order: removals, then adds/retitles, then head-coach designations (which demote any other HC listed
    that season to 'Other'). Applied rows get override=True; added people get provenance 'manual'."""
    cols = ["team_id", "season_year", "name"]
    if ov is None or ov.empty:
        return df, pd.DataFrame(columns=cols)
    out = df.copy()
    order = {"remove": 0, "add": 1, "title": 1, "hc": 2}
    ov = ov[ov["action"].isin(OVERRIDE_ACTIONS)].assign(_o=lambda x: x["action"].map(order)).sort_values("_o")
    removed = []
    for o in ov.itertuples():
        here = (out["team_id"] == o.team_id) & (out["season_year"] == o.season_year)
        person = here & (out["name"] == o.name)
        if o.action == "remove":
            removed.append({"team_id": o.team_id, "season_year": int(o.season_year), "name": o.name})
            out = out[~person]
            continue
        title = "HC" if o.action == "hc" else (o.title_norm or "AC")
        if o.action == "hc":
            out.loc[here & (out["title_norm"] == "HC") & (out["name"] != o.name), ["title_norm", "override"]] = ["Other", True]
        if person.any():
            out.loc[person, ["title_norm", "override"]] = [title, True]
        else:
            out = pd.concat([out, pd.DataFrame([{
                "team_id": o.team_id, "season_year": int(o.season_year), "name": o.name, "title": f"{title} (manual)",
                "title_norm": title, "is_recruiting": False, "sort_order": -1, "source": "manual",
                "provenance": "manual", "inferred": False, "override": True}])], ignore_index=True)
    return out, pd.DataFrame(removed, columns=cols)


# ---------------------------------------------------------------------------
# Offseason edits
# ---------------------------------------------------------------------------

def mark_stale(df: pd.DataFrame, protected: pd.Series | None = None) -> pd.Series:
    """True for listings that are offseason edits rather than a real staff season.

    For a name listed by two or more schools in one season: a protected (manually corrected / aliased)
    listing wins outright; otherwise the listing that continues from the season before wins; otherwise
    the one that is not a forward-only new arrival. Unresolvable conflicts stay (identity code splits
    them and flags them for review)."""
    protected = pd.Series(False, index=df.index) if protected is None else protected.reindex(df.index, fill_value=False)
    key = df["name"].map(name_key)
    have = set(zip(key, df["team_id"], df["season_year"]))
    stale = pd.Series(False, index=df.index)
    multi = df.assign(_k=key).groupby(["_k", "season_year"])["team_id"].transform("nunique") > 1
    for (k, y), g in df[multi].assign(_k=key[multi]).groupby(["_k", "season_year"]):
        prot = protected[g.index]
        if prot.any():
            stale[g.index[~prot.to_numpy()]] = True
            continue
        back = [(k, t, y - 1) in have for t in g["team_id"]]
        fwd_only = [(k, t, y - 1) not in have and (k, t, y + 1) in have for t in g["team_id"]]
        if sum(back) == 1:
            stale[g.index[[not b for b in back]]] = True
        elif len(g) - sum(fwd_only) == 1:
            stale[g.index[fwd_only]] = True
    return stale


# ---------------------------------------------------------------------------
# Inference from neighbouring seasons
# ---------------------------------------------------------------------------

def _inferred_copy(row: dict, season_year: int, parser: str) -> dict:
    """A neighbouring season's row re-dated; provenance reset so nothing (e.g. `override`) leaks across."""
    return {**row, "season_year": season_year, "source": "inferred", "parser": parser, "url": None, "fetched_at": None,
            "provenance": "inferred", "inferred": True, "override": False}


def infer(df: pd.DataFrame) -> pd.DataFrame:
    """Fill missing head coaches and one-season gaps from neighbouring seasons (rows flagged `inferred`)."""
    df = df.copy()
    hc = df[df["title_norm"] == "HC"].groupby(["team_id", "season_year"])["name"].agg(lambda x: sorted(set(x)))
    sole_hc = {k: v[0] for k, v in hc.items() if len(v) == 1}
    have = set(zip(df["team_id"], df["season_year"]))
    new_rows: list[dict] = []

    # 1) staff listed but no HC: the neighbouring seasons' HC, if listed this season under another title
    for team, yr in sorted(have - set(hc.index)):
        here = (df["team_id"] == team) & (df["season_year"] == yr)
        cands = {sole_hc.get((team, yr - 1)), sole_hc.get((team, yr + 1))} - {None}
        listed = [c for c in cands if (here & (df["name"] == c)).any()]
        if len(listed) == 1:
            m = here & (df["name"] == listed[0])
            df.loc[m, ["title_norm", "inferred"]] = ["HC", True]
        elif sole_hc.get((team, yr - 1)) and sole_hc.get((team, yr - 1)) == sole_hc.get((team, yr + 1)):
            prev = df[(df["team_id"] == team) & (df["season_year"] == yr - 1) & (df["name"] == sole_hc[(team, yr - 1)])]
            new_rows.append(_inferred_copy({**prev.iloc[0].to_dict(), "sort_order": -1}, yr, "hc-neighbours"))

    # 2) no staff at all, between two seasons with the same HC: people on both neighbouring staffs
    if not df.empty:
        for team in df["team_id"].unique():
            for yr in range(int(df["season_year"].min()) + 1, int(df["season_year"].max())):
                a, b = sole_hc.get((team, yr - 1)), sole_hc.get((team, yr + 1))
                if (team, yr) in have or not a or a != b:
                    continue
                prev = df[(df["team_id"] == team) & (df["season_year"] == yr - 1)]
                nxt = set(df[(df["team_id"] == team) & (df["season_year"] == yr + 1)]["name"])
                new_rows += [_inferred_copy(r, yr, "gapfill") for r in prev[prev["name"].isin(nxt)].to_dict("records")]

    if new_rows:
        df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
    df["inferred"] = df["inferred"].fillna(False).astype(bool)
    df["override"] = df["override"].fillna(False).astype(bool)
    return df


# ---------------------------------------------------------------------------
# Confidence
# ---------------------------------------------------------------------------

def _snapshot_month(url: str | None) -> tuple[int, int] | None:
    m = _SNAPSHOT.search(url or "")
    return (int(m.group(1)[:4]), int(m.group(1)[4:6])) if m else None


def season_confidence(df: pd.DataFrame, excluded: pd.DataFrame, attempted: set[tuple[str, int]]) -> pd.DataFrame:
    """One row per team-season (attempted or resolved): head coach, staff counts, confidence, reasons."""
    by = dict(iter(df.groupby(["team_id", "season_year"])))
    stale_ts = set(zip(excluded.loc[excluded["reason"] == "stale", "team_id"],
                       excluded.loc[excluded["reason"] == "stale", "season_year"])) if not excluded.empty else set()
    hc = df[df["title_norm"] == "HC"].groupby(["team_id", "season_year"])["coach_id"].agg(lambda x: sorted(set(x.dropna())))
    out = []
    for team, yr in sorted(attempted | set(by)):
        g = by.get((team, yr))
        if g is None or g.empty:
            out.append({"team_id": team, "season_year": yr, "hc_coach_id": None, "hc_name": None, "n_staff": 0,
                        "n_on_court": 0, "source": None, "confidence": 0, "flags": "no staff listing"})
            continue
        flags: list[str] = []
        src = "inferred" if g["provenance"].eq("inferred").all() else ("wayback" if g["source"].eq("wayback").any() else "site")
        score = BASE_SCORE[src]
        if src == "inferred":
            flags.append("season filled from neighbouring seasons (no page)")
        hcs, prev, nxt = hc.get((team, yr), []), hc.get((team, yr - 1), []), hc.get((team, yr + 1), [])
        if not hcs:
            score -= DEDUCT["no_hc"]
            flags.append("no head coach listed")
        elif len(hcs) > 1:
            score -= DEDUCT["co_hc"]
            flags.append("co-/interim head coaches listed")
        if hcs and src != "inferred" and g.loc[g["title_norm"] == "HC", "inferred"].any():
            score -= DEDUCT["hc_inferred"]
            flags.append("head coach inferred from neighbouring seasons")
        if hcs and prev and nxt and prev == nxt and hcs != prev:
            score -= DEDUCT["hc_blip"]
            flags.append("head coach differs from both neighbouring seasons")
        if hcs and hcs in (prev, nxt):
            score += BONUS_CONTINUITY
        snap = _snapshot_month(g["url"].dropna().iloc[0] if g["url"].notna().any() else None)
        if src == "wayback" and snap:
            y, mo = snap
            if not ((y == yr - 1 and mo >= 8) or (y == yr and mo <= 4)):
                score -= DEDUCT["offseason_snapshot"]
                flags.append(f"archived {y}-{mo:02d}, outside the season")
        if (team, yr) in stale_ts:
            score -= DEDUCT["stale_dropped"]
            flags.append("a listed coach was on another school's staff this season (dropped)")
        n_on_court = int(g["title_norm"].isin(ON_COURT).sum())
        if n_on_court < 2:
            score -= DEDUCT["thin_staff"]
            flags.append("fewer than 2 on-court coaches listed")
        if g["override"].any():
            score = max(score, MANUAL_FLOOR)
            flags.append("manually corrected")
        out.append({"team_id": team, "season_year": yr, "hc_coach_id": hcs[0] if hcs else None,
                    "hc_name": ", ".join(sorted(set(g.loc[g["title_norm"] == "HC", "name"]))) or None,
                    "n_staff": len(g), "n_on_court": n_on_court, "source": src,
                    "confidence": int(max(0, min(100, score))), "flags": "; ".join(flags) or None})
    return pd.DataFrame(out)
