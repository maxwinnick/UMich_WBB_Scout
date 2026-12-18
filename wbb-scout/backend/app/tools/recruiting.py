"""AI Assistant / MCP tools: recruit board, headline findings, transfer translation."""

from __future__ import annotations

from typing import Literal

import pandas as pd

from app.api.util import clean, records
from app.tools import tool
from app.tools._fmt import fmt, plink, table

_RECRUIT_COLS = {"player": "Recruit", "class_year": "Class", "rank": "ESPN rank", "grade": "Grade", "position": "Pos",
                 "state": "State", "committed_school": "Committed", "college_role": "College role", "outcome_pct": "Outcome",
                 "expected_pct": "Expected", "value_over_rank": "Value over rank", "tier": "Tier"}


def _recruit_rows(df: pd.DataFrame) -> list[dict]:
    return [{**r, "player": plink(r["name"], r.get("synergy_player_id"))} for r in records(df)]


@tool(read_only=True)
def find_recruits(class_year: int | None = None, query: str | None = None, tier: str | None = None,
                  role: str | None = None, region: str | None = None, state: str | None = None,
                  sort: Literal["rank", "value_over_rank", "outcome_pct", "-value_over_rank"] = "rank",
                  limit: int = 25) -> str:
    """ESPN high-school recruits with college outcomes: outcome percentile, expected outcome for their rank/grade, value over rank and tier.

    Args:
        class_year: HS class, e.g. 2021.
        query: Part of a recruit's name or committed school.
        tier: Star, Starter, Rotation, Reserve, or Unlinked.
        role: College offensive role (Synergy archetype), e.g. ScoringBallHandler.
        region: US region, e.g. South, Midwest.
        state: Two-letter home state, e.g. TX.
        sort: rank (ascending), value_over_rank / outcome_pct (descending: biggest steals first), -value_over_rank (biggest misses first).
        limit: Max rows.
    """
    from app.analytics import views

    r = views().recruits
    if r.empty:
        return "No recruits loaded."
    for col, val in [("class_year", class_year), ("tier", tier), ("college_role", role), ("region", region), ("state", state)]:
        if val:
            r = r[r[col] == val]
    if query:
        r = r[r["name"].str.contains(query, case=False, na=False, regex=False)
              | r["committed_school"].str.contains(query, case=False, na=False, regex=False)]
    key, asc = {"rank": ("rank", True), "value_over_rank": ("value_over_rank", False), "outcome_pct": ("outcome_pct", False),
                "-value_over_rank": ("value_over_rank", True)}[sort]
    r = r.sort_values(key, ascending=asc, na_position="last")
    return f"{len(r)} recruits match.\n\n" + table(_recruit_rows(r), _RECRUIT_COLS, limit)


@tool(read_only=True)
def overview_findings() -> str:
    """Headline findings: how well ESPN rank predicts college outcomes, star/starter rates, biggest steals and misses
    (mature classes only), and which groups ESPN under- or over-ranks (by role, region, circuit, position)."""
    from app.api.main import overview

    o = clean(overview())
    k = o["kpis"]
    if not k:
        return "No recruit data loaded yet."
    out = [(f"Data: {o['source']}. {k['recruits']} ESPN recruits (classes {k['classes'][0]}–{k['classes'][-1]}), {k['linked']} linked "
           f"to college data; {k['transfers_tracked']} transfers tracked."),
           f"- Rank ↔ outcome Spearman ρ: **{fmt(k['rank_outcome_spearman'])}** (1 = perfect order).",
           f"- Top-25 recruits who became Stars: **{fmt(k['top25_star_rate'])}%**.",
           f"- Recruits ranked outside the top 50 who became Starters or Stars: **{fmt(k['outside50_starter_rate'])}%**.",
           f"Steals and misses use classes through {o['mature_through_class']} (3+ college seasons)."]
    out.append("### Biggest steals (beat their rank)\n" + table(_recruit_rows(pd.DataFrame(o["steals"])), _RECRUIT_COLS))
    out.append("### Biggest misses\n" + table(_recruit_rows(pd.DataFrame(o["busts"])), _RECRUIT_COLS))
    gcols = {"group": "Group", "mean": "Avg value over rank", "count": "n", "se": "SE"}
    for key, lab in [("by_role", "college role"), ("by_region", "region"), ("by_circuit", "AAU circuit"),
                     ("by_position", "position"), ("by_hub", "exposure hub")]:
        g = sorted(o.get(key) or [], key=lambda x: -(x["mean"] or 0))
        if g:
            out.append(f"### Value over rank by {lab} (positive = ESPN under-ranks them)\n" + table(g, gcols, 12))
    return "\n\n".join(out)


@tool(read_only=True)
def transfers(cycle_year: int | None = None, move: Literal["Step up", "Lateral", "Step down"] | None = None,
              role: str | None = None, outcome: Literal["Translated", "Held steady", "Struggled", "Pending"] | None = None,
              query: str | None = None, limit: int = 25) -> str:
    """How transfers translated: CIS percentile and PPP before vs after the move, by move type (step up = mid-major to power),
    plus averages by role and by pre-transfer usage.

    Args:
        cycle_year: Portal cycle (spring year), e.g. 2025.
        move: Step up, Lateral, or Step down.
        role: Offensive role before the move.
        outcome: Translated (+5 CIS pct or more), Held steady, Struggled (-10 or worse), Pending.
        query: Part of a player or school name.
        limit: Max rows.
    """
    from app.api.main import transfers as api_transfers

    d = clean(api_transfers(cycle_year, move, role))
    rows = d["rows"]
    if outcome:
        rows = [r for r in rows if r["outcome"] == outcome]
    if query:
        q = query.lower()
        rows = [r for r in rows if q in f"{r['name']} {r['from_team']} {r['to_team']}".lower()]
    rows = [{**r, "player": plink(r["name"], r["player_id"])} for r in rows]
    out = [f"{len(rows)} transfers match (sorted by CIS change).\n\n" + table(
        rows, {"player": "Player", "cycle_year": "Cycle", "from_team": "From", "to_team": "To", "move": "Move", "role": "Role",
               "pre_cis_pct": "CIS before", "post_cis_pct": "CIS after", "delta_cis_pct": "Δ CIS", "delta_ppp": "Δ PPP",
               "outcome": "Outcome"}, limit)]
    if d["by_role"]:
        out.append("### Step-ups: Δ CIS by role\n" + table(d["by_role"], {"group": "Role", "mean": "Avg Δ CIS", "count": "n"}))
    if d["by_usage"]:
        out.append("### Δ PPP by pre-transfer usage\n" + table(d["by_usage"], {"usage_band": "Usage", "move": "Move",
                                                                               "mean": "Avg Δ PPP", "count": "n"}))
    return "\n\n".join(out)
