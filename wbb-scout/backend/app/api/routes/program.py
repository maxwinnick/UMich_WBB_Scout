"""Program workspace: one team across seasons, with staff, players and coaching transitions linked."""

from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

from app.api.util import clean
from app.db import query_df

router = APIRouter(prefix="/api/program", tags=["program"])


def _rec(df: pd.DataFrame) -> list[dict]:
    return [] if df is None or df.empty else df.astype(object).where(df.notna(), None).to_dict("records")


def _names() -> dict[str, str]:
    from app.coaches_impact import teams

    return teams().set_index("team_id")["name"].to_dict()


@router.get("/changes")
def league_changes(season_year: int | None = None):
    """Head-coach changes in a season with turnover + style shift vs. teams that kept their coach."""
    from app.coaching_changes import changes

    c = changes()
    if c.empty:
        return clean({"season_year": season_year, "changes": [], "baseline": {}, "seasons": []})
    seasons = sorted(int(y) for y in c.loc[c["hc_change"], "season_year"].unique())
    played = sorted(int(y) for y in c.loc[c["hc_change"] & c["retention"].notna(), "season_year"].unique())
    y = season_year or (played[-1] if played else seasons[-1])  # default: latest season with player data
    d = c[c["season_year"] == y]
    nm = _names()
    ch = d[d["hc_change"]].copy()
    for col in ("team_id", "old_hc_to", "new_hc_from"):
        ch[col + "_name"] = ch[col].map(nm)
    keep = ["team_id", "team_id_name", "season_year", "hc_coach_id", "hc_name", "hc_coach_id_prev", "hc_name_prev",
            "change_confidence", "retention", "minutes_returning", "transferred", "followed_old", "transfers_in",
            "came_with_coach", "new_to_d1", "mix_shift", "d_pace", "d_three_rate", "d_net_ppp", "old_hc_to",
            "old_hc_to_name", "old_hc_to_title", "new_hc_from", "new_hc_from_name", "new_hc_kind"]
    kept = d[~d["hc_change"]]
    base = {k: (None if kept.empty or kept[k].isna().all() else float(kept[k].mean()))
            for k in ("retention", "minutes_returning", "transferred", "transfers_in", "mix_shift", "d_pace", "d_net_ppp")}
    base["n"] = len(kept)
    return clean({"season_year": y, "seasons": seasons, "changes": _rec(ch[[k for k in keep if k in ch]]),
                  "baseline": base, "kept": _rec(kept[["team_id", "retention", "mix_shift"]])})


@router.get("/player/{player_id}")
def player_coaches(player_id: str):
    """A player's career as seasons x (team, head coach, staff confidence, minutes, CIS)."""
    from app.coaching_changes import player_staff

    ps = player_staff()
    p = ps[ps["player_id"] == player_id].sort_values("season_year")
    if p.empty:
        raise HTTPException(404, "player not found")
    return clean({"player_id": player_id, "name": p["name"].iloc[-1], "seasons": _rec(p)})


@router.get("/{team_id}")
def program(team_id: str):
    """Everything the workspace needs for one program: season strip, staff lanes, roster lanes,
    and per-season transitions (turnover, arrivals, style shift vs. baseline)."""
    from app.coaches_impact import teams
    from app.coaching_changes import arrivals, changes, hc, play_type_shift, turnover

    t = teams()
    info = t[t["team_id"] == team_id]
    if info.empty:
        raise HTTPException(404, "team not found")
    nm = t.set_index("team_id")["name"].to_dict()

    seasons = hc()
    seasons = seasons[seasons["team_id"] == team_id].sort_values("season_year")
    staff = query_df("""SELECT s.season_year, s.name, s.coach_id, s.title, s.title_norm, s.inferred, s.source,
                               s.sort_order, s.image_url, c.head_coach_years
                        FROM staff_resolved s LEFT JOIN coaches c USING (coach_id)
                        WHERE s.team_id = ?""", [team_id])
    # on-court staff + DPD as lanes; others collapsed client-side
    lanes = []
    for cid, g in staff.dropna(subset=["coach_id"]).groupby("coach_id"):
        g = g.sort_values("season_year")
        lanes.append({"coach_id": cid, "name": g["name"].iloc[-1], "image_url": g["image_url"].dropna().iloc[-1] if g["image_url"].notna().any() else None,
                      "head_coach_years": None if pd.isna(g["head_coach_years"].iloc[0]) else int(g["head_coach_years"].iloc[0]),
                      "cells": [{"season_year": int(r.season_year), "title_norm": r.title_norm, "title": r.title,
                                 "inferred": bool(r.inferred) if r.inferred is not None and not pd.isna(r.inferred) else False}
                                for r in g.itertuples()]})
    rank = {"HC": 0, "AHC": 1, "AC": 2, "DPD": 3, "DBO": 4, "Video": 5, "GA": 6, "Strength": 7, "Trainer": 8, "Other": 9}
    lanes.sort(key=lambda l: (min(rank.get(c["title_norm"], 9) for c in l["cells"]), l["cells"][0]["season_year"]))

    # roster lanes: player x season on this team (Synergy), with entry and exit context
    to = turnover()
    ar = arrivals()
    mine = to[to["team_id"] == team_id]  # seasons on this team, with what happened next
    coach_name = query_df("SELECT coach_id, name FROM coaches").set_index("coach_id")["name"].to_dict()
    players: dict[str, dict] = {}
    for r in mine.sort_values("prev_year").itertuples():
        p = players.setdefault(r.player_id, {"player_id": r.player_id, "name": r.name, "cells": []})
        p["cells"].append({"season_year": int(r.prev_year), "minutes": float(r.minutes), "cis_pct": None if pd.isna(r.cis_pct) else float(r.cis_pct),
                           "role": r.offensive_role if isinstance(r.offensive_role, str) else None,
                           "next": r.status, "next_team": None if pd.isna(r.next_team) else nm.get(r.next_team, r.next_team),
                           "followed": None if pd.isna(r.followed_coach) else coach_name.get(r.followed_coach, r.followed_coach)})
    ins = ar[ar["team_id"] == team_id]
    entry = {(r.player_id, int(r.season_year)): {"kind": r.kind, "from": None if pd.isna(r.prev_team) else nm.get(r.prev_team, r.prev_team),
                                                 "with": None if pd.isna(r.with_coach) else coach_name.get(r.with_coach, r.with_coach)}
             for r in ins.itertuples()}
    for p in players.values():
        for c in p["cells"]:
            e = entry.get((p["player_id"], c["season_year"]))
            if e:
                c["entry"] = e
        p["first"] = p["cells"][0]["season_year"]
        p["minutes"] = sum(c["minutes"] for c in p["cells"])
    roster = sorted(players.values(), key=lambda p: (p["first"], -p["minutes"]))

    # transitions y-1 -> y for this team
    ch = changes()
    ch = ch[ch["team_id"] == team_id].copy()
    trans = []
    for r in ch.sort_values("season_year").to_dict("records"):
        y = int(r["season_year"])
        out_rows = mine[mine["season_year"] == y]
        in_rows = ins[ins["season_year"] == y]
        r = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()}
        r["old_hc_to_name"] = nm.get(r.get("old_hc_to")) if r.get("old_hc_to") else None
        r["new_hc_from_name"] = nm.get(r.get("new_hc_from")) if r.get("new_hc_from") else None
        r["departures"] = [{"player_id": x.player_id, "name": x.name, "status": x.status, "minutes": float(x.minutes),
                            "cis_pct": None if pd.isna(x.cis_pct) else float(x.cis_pct),
                            "to": None if pd.isna(x.next_team) else nm.get(x.next_team, x.next_team),
                            "followed": None if pd.isna(x.followed_coach) else coach_name.get(x.followed_coach)}
                           for x in out_rows.sort_values("minutes", ascending=False).itertuples()]
        r["arrivals"] = [{"player_id": x.player_id, "name": x.name, "kind": x.kind, "minutes": float(x.minutes),
                          "cis_pct": None if pd.isna(x.cis_pct) else float(x.cis_pct),
                          "from": None if pd.isna(x.prev_team) else nm.get(x.prev_team, x.prev_team),
                          "with": None if pd.isna(x.with_coach) else coach_name.get(x.with_coach)}
                         for x in in_rows.sort_values("minutes", ascending=False).itertuples()]
        r["play_types"] = play_type_shift(team_id, y)
        trans.append(r)

    return clean({"team": _rec(info)[0], "seasons": _rec(seasons), "staff": lanes, "roster": roster, "transitions": trans})
