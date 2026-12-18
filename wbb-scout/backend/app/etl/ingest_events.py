"""Synergy possession events -> shots on the court, situations, lineups.

/api/seasons/{sid}/leagues/{lg}/teams/{tid}/events returns that team's *offensive* events
(~4.3k per season). Loading every D1 team for a season also gives each team's defense
(events where it is the `defense`).

Coordinates: hoop at (0, 0), units are tenths of a foot; x<0 is the left of the hoop,
y>0 is toward half court.
"""

from __future__ import annotations

import math
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from rich import print

from app.db import connect, query_df, upsert_df
from app.etl.ingest_synergy import D1_BODY_NAME
from app.sources.synergy import SynergyClient

LEAGUE = "54457dce300969b132fcfb38"

PLAY_TYPE = {"Spot_Up": "SpotUp", "Post_Up": "PostUp", "ISO": "Iso", "PandRBallHandler": "PandRBallHandler",
             "PandRRollMan": "PandRRollMan", "Cut": "Cut", "Transition": "Transition",
             "OffensiveRebound": "OffensiveRebound", "OffScreen": "OffScreen", "HandOff": "HandOff",
             "NoPlayType": "Misc", "NonPossession": "NonPossession"}
SHOT_TOKENS = {"Make2Pts": (2, True), "Miss2Pts": (2, False), "Make3Pts": (3, True), "Miss3Pts": (3, False),
               "Make2PtsFoul": (2, True), "Make3PtsFoul": (3, True)}


def zone(x: float | None, y: float | None, three: bool) -> str | None:
    if x is None or y is None:
        return None
    d = math.hypot(x, y) / 10  # feet
    if three:
        return "Corner 3" if y <= 90 else "Above-break 3"
    if d <= 4:
        return "Rim"
    if abs(x) <= 60 and y <= 140:
        return "Paint"
    return "Mid-range"


def parse(e: dict, team_id: str, season_id: str) -> dict:
    tokens = [p.get("name") for p in e.get("plays") or []]
    pt = PLAY_TYPE.get(tokens[0], tokens[0]) if tokens else None
    shot = next((SHOT_TOKENS[t] for t in tokens if t in SHOT_TOKENS), None)
    fga = shot is not None
    three = bool(shot and shot[0] == 3)
    made = bool(shot and shot[1])
    ftm = e.get("ftMade") or 0
    pts = (shot[0] if made else 0) + ftm
    x, y = e.get("shotX"), e.get("shotY")
    lineup = sorted(p.get("id") for p in e.get("offensiveLineup") or [] if p.get("id"))
    g = e.get("game") or {}
    off_id = (e.get("offense") or {}).get("id")
    return {
        "event_id": e.get("id"), "season_id": season_id, "team_id": team_id,
        "game_id": g.get("id"), "game_date": (g.get("date") or "")[:10],
        "offense_id": off_id, "defense_id": (e.get("defense") or {}).get("id"),
        "defense_name": (e.get("defense") or {}).get("name"), "is_home": e.get("isHome"),
        "quarter": e.get("gameQuarter"), "clock": e.get("clock"),
        "score_diff": ((e.get("homeScore") or 0) - (e.get("awayScore") or 0)) * (1 if e.get("isHome") else -1),
        "o_player_id": (e.get("oPlayer") or {}).get("id"), "o_player": (e.get("oPlayer") or {}).get("name"),
        "d_player_id": (e.get("dPlayer") or {}).get("id"), "d_player": (e.get("dPlayer") or {}).get("name"),
        "r_player_id": (e.get("rPlayer") or {}).get("id"),
        "play_type": pt, "possession": pt != "NonPossession", "tokens": "|".join(t for t in tokens if t),
        "fga": fga, "three": three, "made": made, "and_one": "Make2PtsFoul" in tokens or "Make3PtsFoul" in tokens,
        "fta": e.get("ftAttempt") or 0, "ftm": ftm, "points": pts,
        "turnover": "Turnover" in tokens, "shooting_foul": "FreeThrow" in tokens,
        "shot_x": x if fga else None, "shot_y": y if fga else None,
        "shot_zone": zone(x, y, three) if fga else None,
        "shot_dist": round(math.hypot(x, y) / 10, 1) if fga and x is not None and y is not None else None,
        "shot_quality": e.get("shotQuality") if fga else None,
        "guarded": "Guarded" in tokens, "open": "Open" in tokens,
        "off_dribble": any(t in tokens for t in ("DribbleJumper", "FromDribble", "DribbleMove", "DrivesLeft", "DrivesRight")),
        "catch_shoot": "NoDribbleJumper" in tokens,
        "pick_and_roll": bool(e.get("pickAndRoll")), "vs_zone": bool(e.get("zone")), "vs_press": bool(e.get("press")),
        "ato": bool(e.get("ato")), "sob": bool(e.get("sob")), "eob": bool(e.get("eob")),
        "short_clock": bool(e.get("shortClock")), "hard_double": bool(e.get("hardDouble")), "heave": bool(e.get("heave")),
        "lineup": ",".join(lineup) if len(lineup) == 5 else None,
    }


_lock = threading.Lock()


def fetch_team_events(syn: SynergyClient, team_id: str, season_id: str) -> int:
    rows = [parse(r, team_id, season_id)
            for r in syn.paginate(f"/api/seasons/{season_id}/leagues/{LEAGUE}/teams/{team_id}/events")]
    df = pd.DataFrame(rows)
    with _lock, connect() as con:
        if not df.empty:
            df = df.dropna(subset=["event_id"]).drop_duplicates("event_id")
            upsert_df(con, "syn_events", df)
        con.execute("INSERT OR REPLACE INTO syn_event_loads VALUES (?, ?, ?, now())", [team_id, season_id, len(df)])
    return len(df)


def ensure_team_events(team_id: str, season_id: str) -> bool:
    """Load one team-season on demand (≈15-20 s). Returns True if events are available."""
    have = query_df("SELECT 1 FROM syn_event_loads WHERE team_id = ? AND season_id = ?", [team_id, season_id])
    if not have.empty:
        return True
    try:
        fetch_team_events(SynergyClient(), team_id, season_id)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[red]event fetch failed[/red] {team_id} {season_id}: {e}")
        return False


def ingest_season_events(season_year: int, workers: int = 12, refresh: bool = False) -> dict:
    sid = query_df("SELECT season_id FROM syn_seasons WHERE year = ?", [season_year])["season_id"].iloc[0]
    teams = query_df("""SELECT DISTINCT team_id FROM syn_team_seasons WHERE season_id = ?""", [sid])["team_id"].tolist()
    if not refresh:
        done = set(query_df("SELECT team_id FROM syn_event_loads WHERE season_id = ?", [sid])["team_id"])
        teams = [t for t in teams if t not in done]
    print(f"{season_year}: {len(teams)} teams to load")
    syn = SynergyClient()
    syn._access_token()
    n, errors = 0, 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fetch_team_events, syn, t, sid): t for t in teams}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                n += f.result()
            except Exception as e:  # noqa: BLE001
                errors += 1
                print(f"[red]{futs[f]}[/red] {str(e)[:120]}")
            if i % 25 == 0:
                print(f"  {i}/{len(teams)} teams · {n:,} events")
    return {"season": season_year, "teams": len(teams), "events": n, "errors": errors, "d1_body": D1_BODY_NAME}
