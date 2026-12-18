"""Synergy leagues around the D1 seasons: girls' grassroots circuits, high school, junior college, college in every
division (and D1 before the main database starts), clubs outside the US, and the WNBA.

Typical flow:
    wbb pathways ingest                 # every league below, every season with data; resumable
    wbb pathways ingest --levels pro    # only the WNBA

Per league season: the bulk careers call (who played, for which team, and her other leagues: this is what links an
EYBL id to the D1 person), the season boxscore, Synergy's projections, and offensive play types. Offensive roles
come once per league. Finished seasons are pulled once; the two most recent of each league again on every run.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from rich import print

from app.db import connect, query_df, set_meta, upsert_df
from app.etl.ingest_intl import _box_row, _club_year
from app.etl.ingest_synergy import PLAY_TYPES, _g
from app.sources.synergy import SynergyClient

# Synergy league name -> level. Names, not ids: the account's league list is the source of truth.
LEAGUES = {
    "Nike Girls EYBL": "grassroots", "Nike Girls EYCL": "grassroots", "Nike Girls Open Competition": "grassroots",
    "Adidas Girls": "grassroots", "Under Armour Girls": "grassroots", "New Balance - P32 Girls": "grassroots",
    "Puma PRO16 Girls": "grassroots", "Non-Circuit Exposure Events Girls": "grassroots",
    "NCAA Academy - Girls": "grassroots", "Underrated Tour Steph Curry UA Girls": "grassroots",
    "High School Girls": "high_school", "High School Girls Summer Session": "high_school",
    "Scholastic Events - Girls": "high_school", "Ontario Scholastic Basketball Association - Girls": "high_school",
    "WNBA": "pro",
    "Junior College - Women": "juco", "JUCO Womens - Summer Session": "juco",
    "International Women": "club",      # clubs outside the US: LFB, Liga Femenina, EuroLeague Women, ...
    "College Women": "college",         # every division and every season Synergy has, not only the D1 seasons in syn_player_seasons
}
LEVELS = ("grassroots", "high_school", "pro", "juco", "club", "college")
# College Women is ~20,000 players a season across all divisions. D1 play types, roles and projections are already in
# the syn_* tables, so here it is the box line and the career link only.
LIGHT = {"college"}


def _careers(syn: SynergyClient, league_id: str, sid: str) -> list[dict]:
    items, skip = [], 0
    while True:
        body = syn.get("/api/playerCareers", leagueId=league_id, seasonId=sid, skip=skip, take=512)
        res = body.get("result") or []
        for c in res:
            for it in c.get("items") or []:
                items.append({
                    "career_id": c.get("id"), "player_id": _g(it, "player", "id"),
                    "season_id": _g(it, "season", "id"), "season_name": _g(it, "season", "name"),
                    "season_year": _club_year(_g(it, "season", "name")),
                    "league_abbr": _g(it, "league", "abbr"), "league_name": _g(it, "league", "name"),
                    "team_id": _g(it, "team", "id") or "", "team_name": _g(it, "team", "fullName"),
                    "conference": _g(it, "team", "conference", "name"), "division": _g(it, "team", "division", "name"),
                })
        skip += len(res)
        if not res or skip >= (body.get("totalRecords") or 0):
            return items


def _projection(r: dict, sid: str) -> dict:
    return {"player_id": _g(r, "player", "id"), "season_id": sid,
            "points": r.get("offensivePoints"), "possessions": r.get("offensivePossessions"),
            "assists": r.get("offensiveAssists"), "off_reb": r.get("offensiveRebounds"), "def_reb": r.get("defensiveRebounds"),
            "steals": r.get("steals"), "blocks": r.get("blocks"), "turnovers": r.get("turnovers"),
            "ppp": r.get("pointsPerPossession"), "ppp_on_ball": r.get("pointsPerPossessionOnBall"),
            "ppp_off_ball": r.get("pointsPerPossessionOffBall"), "fg_pct": r.get("fgPercent"),
            "fg3_pct": r.get("offensive3PointsPercent"), "ft_pct": r.get("ftPercent"),
            "shot_quality": r.get("offensiveShotQuality"), "shot_making": r.get("offensiveShotMaking"),
            "fg3_rate": r.get("offensive3PointsAttemptRate"), "updated": r.get("lastUpdated")}


def _play_type(r: dict, sid: str, pt: str) -> dict:
    st = r.get("stats") or {}
    return {"player_id": _g(r, "player", "id"), "season_id": sid, "play_type": pt,
            "possessions": st.get("possessions"), "points": st.get("points"), "ppp": st.get("ppp"),
            "time_pct": None if st.get("timePercent") is None else round(st["timePercent"] * 100, 2),
            "ppp_rank": st.get("pppRank"), "fgm": st.get("fgMade"), "fga": st.get("fgAttempt"),
            "fg3m": st.get("shot3Made"), "fg3a": st.get("shot3Attempt"), "fta": st.get("ftAttempt"),
            "turnovers": st.get("turnover")}


def _comps(syn: SynergyClient, sid: str) -> list[dict]:
    rows = []
    for c in syn.player_comps(sid):
        pid = _g(c, "player", "id")
        for x in c.get("comps") or []:
            rows.append({"player_id": pid, "season_id": sid, "category": c.get("category"), "rank": x.get("rank"),
                         "comp_player_id": _g(x, "player", "id"), "comp_name": _g(x, "player", "name"),
                         "comp_league": _g(x, "league", "name"), "comp_season": _g(x, "season", "name"), "score": x.get("score")})
    return rows


def _pull_season(syn: SynergyClient, lg: dict, s: dict, play_types: bool) -> dict:
    sid = s["id"]
    light = lg["level"] in LIGHT
    out = {"season": s, "league": lg, "box": [], "careers": [], "proj": [], "pt": [], "comps": [], "errors": []}
    try:
        for b in syn.season_player_boxscores(sid):
            r = _box_row(b, sid, s["year"], "")
            del r["comp_id"]
            out["box"].append({**r, "shot_quality": b.get("averageShotQuality"), "shot_making": b.get("shotMaking")})
    except Exception as e:  # noqa: BLE001 - one season failing must not lose the others; the next run retries it
        out["errors"].append(f"box: {e}"[:160])
        return out
    if not out["box"]:
        return out
    jobs = [("careers", lambda: _careers(syn, lg["id"], sid))]
    if not light:
        jobs += [("proj", lambda: [_projection(r, sid) for r in syn.player_projections(sid)]), ("comps", lambda: _comps(syn, sid))]
    for kind, fn in jobs:
        try:
            out[kind] = fn()
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{kind}: {e}"[:160])
    if play_types and not light:
        for pt in PLAY_TYPES:
            try:
                out["pt"] += [_play_type(r, sid, pt) for r in syn.player_play_type_stats(sid, play_type=pt, defensive=False)]
            except Exception as e:  # noqa: BLE001
                out["errors"].append(f"{pt}: {e}"[:160])
    return out


def _roles(syn: SynergyClient, league_id: str) -> pd.DataFrame:
    """Offensive role per player-season, taken from the league's all-competitions definition."""
    rows = []
    for r in syn.player_roles(league_id):
        pid = _g(r, "player", "id")
        for x in r.get("offensiveRoles") or []:
            if str(x.get("competitionDefinitionKey") or "").endswith(":ALL") and x.get("offensiveRole") not in (None, "Unknown", "NotEnoughData"):
                rows.append({"player_id": pid, "season_id": x.get("seasonId"), "offensive_role": x.get("offensiveRole")})
    return pd.DataFrame(rows, columns=["player_id", "season_id", "offensive_role"]).drop_duplicates(["player_id", "season_id"])


def ingest_pathways(levels: tuple[str, ...] = LEVELS, from_year: int = 2010, workers: int = 4, refresh: bool = False,
                    play_types: bool = True) -> dict:
    syn = SynergyClient()
    with connect():  # apply the schema (the pathways tables on an older database)
        pass
    leagues = [{"id": lg["id"], "abbr": lg.get("abbr"), "name": lg.get("name"), "level": LEAGUES[lg.get("name")]}
               for lg in syn.leagues() if LEAGUES.get(lg.get("name")) in levels]
    leagues.sort(key=lambda lg: (lg["level"] in LIGHT, lg["name"]))   # the huge college pull goes last
    done = set() if refresh else set(query_df("SELECT season_id FROM syn_path_loads WHERE kind = 'season'")["season_id"])
    counts = {"leagues": len(leagues), "seasons": 0, "box": 0, "careers": 0, "projections": 0, "play_types": 0, "comps": 0, "errors": 0}

    for lg in leagues:
        seasons = [{"id": s["id"], "name": s.get("name"), "year": _club_year(s.get("name"))} for s in syn.seasons(lg["id"])]
        seasons = sorted([s for s in seasons if (s["year"] or 0) >= from_year], key=lambda s: (s["year"], s["name"] or ""))
        with_data = set(query_df("SELECT DISTINCT season_id FROM syn_path_box WHERE league_abbr = ?", [lg["abbr"]])["season_id"])
        live = {s["id"] for s in seasons[-2:]}
        todo = [s for s in seasons if s["id"] not in done or s["id"] in live][::-1]   # newest first: the seasons most asked about
        print(f"[bold]{lg['name']}[/bold] ({lg['level']}): {len(seasons)} seasons, {len(todo)} to pull")
        if not todo:
            continue
        any_data = False
        # a batch of seasons at a time, saved as it lands: an interrupted run keeps what it has and resumes from there
        for i in range(0, len(todo), workers):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(lambda s, lg=lg: _pull_season(syn, lg, s, play_types), todo[i:i + workers]))
            any_data = any_data or any(r["box"] for r in results)
            with connect() as con:
                for r in results:
                    s, sid = r["season"], r["season"]["id"]
                    counts["errors"] += len(r["errors"])
                    if r["errors"]:
                        print(f"  {s['name']}: {r['errors'][:2]}")
                    if any(e.startswith("box") for e in r["errors"]):
                        continue  # not marked loaded: retried on the next run
                    box = pd.DataFrame(r["box"])
                    if not box.empty:
                        box = box.dropna(subset=["player_id"]).drop_duplicates(["player_id", "season_id"])
                        box = box[box["games"].fillna(0) > 0]
                        ci = pd.DataFrame(r["careers"])
                        if not ci.empty:
                            ci = ci.dropna(subset=["career_id", "player_id", "season_id"])
                            counts["careers"] += upsert_df(con, "syn_path_careers",
                                                           ci.drop_duplicates(["career_id", "player_id", "season_id", "team_id"]))
                            here = ci[ci["season_id"] == sid].drop_duplicates("player_id").set_index("player_id")
                            for col, src in [("team_id", "team_id"), ("team_name", "team_name"), ("division", "division"), ("tier", "conference")]:
                                box[col] = box["player_id"].map(here[src])
                        box = box.assign(league_abbr=lg["abbr"], league_name=lg["name"], level=lg["level"], season_name=s["name"])
                        counts["box"] += upsert_df(con, "syn_path_box", box)
                        for key, table, pk, name in [
                                ("proj", "syn_path_projections", ["player_id", "season_id"], "projections"),
                                ("pt", "syn_path_play_types", ["player_id", "season_id", "play_type"], "play_types"),
                                ("comps", "syn_path_comps", ["player_id", "season_id", "category", "rank"], "comps")]:
                            df = pd.DataFrame(r[key])
                            if not df.empty:
                                counts[name] += upsert_df(con, table, df.dropna(subset=["player_id", *pk[2:]]).drop_duplicates(pk))
                        counts["seasons"] += 1
                    con.execute("INSERT OR REPLACE INTO syn_path_loads VALUES (?, 'season', ?, now())", [sid, len(r["box"])])
                    print(f"  {s['name']}: {len(r['box'])} players · {len(r['proj'])} projections · {len(r['pt'])} play-type rows")
        try:
            roles = _roles(syn, lg["id"]) if lg["level"] not in LIGHT and (any_data or with_data) else pd.DataFrame()
        except Exception as e:  # noqa: BLE001
            print(f"  roles unavailable: {e}")
            roles = pd.DataFrame()
        if not roles.empty:
            with connect() as con:
                con.register("_roles", roles)
                con.execute("""UPDATE syn_path_box b SET offensive_role = r.offensive_role FROM _roles r
                               WHERE b.player_id = r.player_id AND b.season_id = r.season_id""")
                con.unregister("_roles")
    with connect() as con:
        set_meta(con, "pathways_last_ingest", pd.Timestamp.utcnow().isoformat())
    from app.pathways import build_players

    counts["people"] = build_players()
    print(counts)
    return counts
