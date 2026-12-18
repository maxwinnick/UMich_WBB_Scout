"""FIBA women's national-team data (Synergy league "FIBA - National Teams - Women").

Typical flow:
    wbb intl ingest --from-year 2014        # competitions, games, box per competition, careers, play types
    wbb intl model                          # translation model -> intl_* tables

Synergy quirks (verified Oct 2026):
  * Every age group of a country is its own team ("Spain U18", "Spain U20"); the team's `conference` is the
    age group ("Under 18") and `division` the region ("Europe - U18").
  * Season boxscores carry no team. /api/playerCareers?leagueId&seasonId returns, in 512-row pages, the full
    career (every league: NW, CW, IW, WNBA, ...) of everyone who played that season; its NW items give the team.
    That one bulk call replaces per-player findByPlayer lookups and links players to D1.
  * /seasons/{id}/players/boxscore?competitionDefinitionKey=... selects the players who appeared in that
    competition but returns their *season* totals: a Spain U16 player with 4 friendlies and 7 Europe U16 games
    gets 11 games under both. The per-player endpoint does honour the filter, so anyone who appears in more
    than one competition in a season is re-pulled per competition (`split_multi_comp`).
    /api/games lists which competitions actually ran each season, so we only query those.
  * "International Juniors" (5ff4a9c1d31c0fe8e55ab6b5) is men's club youth only (Adriatic U19, NBBL, ...):
    none of its 3,725 careers include a women's league. Recorded in meta, not ingested.
"""

from __future__ import annotations

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from rich import print

from app.db import connect, query_df, set_meta, upsert_df
from app.etl.ingest_synergy import PLAY_TYPES, _g
from app.sources.synergy import SynergyClient

FIBA_WOMEN = "54457dce300969b132fcfb41"
INTL_JUNIORS = "5ff4a9c1d31c0fe8e55ab6b5"
INTL_WOMEN = "544d0415300969b1320155a0"  # clubs outside the US: LFB, Liga Femenina, EuroLeague Women, ...


def parse_competition(name: str) -> dict:
    """'FIBA Europe U18 - Division B ( W )' -> age tier U18, division B, region Europe."""
    n = name or ""
    m = re.search(r"U\s?-?(1[5-9]|20)\b", n, re.IGNORECASE)
    if m:
        age = f"U{m.group(1)}"
    elif re.search(r"University", n, re.IGNORECASE):
        age = "University"
    elif re.search(r"Exhibition|^National|Regular Season|Albert Schweitzer", n, re.IGNORECASE):
        age = "Other"
    else:
        age = "Senior"
    if re.search(r"Albert Schweitzer", n, re.IGNORECASE):  # U18 invitational in Mannheim
        age = "U18"
    if re.search(r"Division\s*C|Small Countries|Small States", n, re.IGNORECASE):
        div = "C"
    elif re.search(r"Division\s*B|div\s*B|Qualif|Challenger", n, re.IGNORECASE):
        div = "B"
    else:
        div = "A"
    if re.search(r"Europe|Euro", n, re.IGNORECASE):
        region = "Europe"
    elif re.search(r"Americ|Centrobasket|South American|COCABA|Caribbean|CONCENCABA|Pan Am", n, re.IGNORECASE):
        region = "Americas"
    elif re.search(r"Asia", n, re.IGNORECASE):
        region = "Asia"
    elif re.search(r"Africa|Afro", n, re.IGNORECASE):
        region = "Africa"
    elif re.search(r"Oceania", n, re.IGNORECASE):
        region = "Oceania"
    else:
        region = "World"
    return {"age_tier": age, "division": div, "region": region,
            "youth": age in {"U15", "U16", "U17", "U18", "U19", "U20"}}


def country_of(team_name: str | None) -> str | None:
    """'Spain U18' / 'BrazilU17' -> 'Spain' / 'Brazil'."""
    if not isinstance(team_name, str) or not team_name:
        return None
    return re.sub(r"(\s*U\s?-?\d{2})?(\s*\(\s*W\s*\)|\s+W)?$", "", team_name.strip()).strip() or team_name


def _year(name: str | None) -> int | None:
    ys = [int(y) for y in re.findall(r"(?:19|20)\d{2}", name or "")]
    return max(ys) if ys else None


def ingest_competitions(syn: SynergyClient) -> pd.DataFrame:
    rows = []
    for d in syn.paginate(f"/api/leagues/{FIBA_WOMEN}/competitions/definitions"):
        key = d.get("competitionKey") or ""
        rows.append({"comp_id": key.split(":")[-1], "comp_key": key,
                     "name": re.sub(r"\s*\(\s*W\s*\)\s*$|\s+W$", "", d.get("name") or "").strip(),
                     **parse_competition(d.get("name") or "")})
    df = pd.DataFrame(rows)
    with connect() as con:
        upsert_df(con, "syn_intl_competitions", df)
    return df


def _games(syn: SynergyClient, sid: str, year: int) -> list[dict]:
    out = []
    for g in syn.paginate("/api/games", leagueId=FIBA_WOMEN, seasonId=sid):
        out.append({
            "game_id": g.get("id"), "season_id": sid, "season_year": year, "comp_id": _g(g, "competition", "id"),
            "game_date": (g.get("date") or "")[:10],
            "home_team_id": _g(g, "homeTeam", "id"), "home_team": _g(g, "homeTeam", "fullName"),
            "away_team_id": _g(g, "awayTeam", "id"), "away_team": _g(g, "awayTeam", "fullName"),
            "home_score": g.get("homeScore"), "away_score": g.get("awayScore"), "status": g.get("status"),
        })
    return out


def _box_row(b: dict, sid: str, year: int, comp_id: str) -> dict:
    return {
        "player_id": _g(b, "player", "id"), "season_id": sid, "comp_id": comp_id, "season_year": year,
        "name": re.sub(r"\s+", " ", _g(b, "player", "name") or "").strip(),
        "games": b.get("gamesPlayed"), "minutes": round((b.get("secondsPlayed") or 0) / 60, 1),
        "possessions": b.get("possessions"), "points": b.get("points"),
        "fgm": b.get("fgMade"), "fga": b.get("fgAttempt"), "fg3m": b.get("shot3Made"), "fg3a": b.get("shot3Attempt"),
        "ftm": b.get("ftMade"), "fta": b.get("ftAttempt"), "off_reb": b.get("offReb"), "def_reb": b.get("defReb"),
        "assists": b.get("assists"), "steals": b.get("steals"), "blocks": b.get("blocks"),
        "turnovers": b.get("turnovers"), "fouls": b.get("fouls"), "ppp": b.get("ppp"),
    }


def _careers(syn: SynergyClient, sid: str) -> list[dict]:
    """Bulk careers of everyone in the FIBA Women league this season (page shape: result/totalRecords)."""
    items, skip = [], 0
    while True:
        body = syn.get("/api/playerCareers", leagueId=FIBA_WOMEN, seasonId=sid, skip=skip, take=512)
        res = body.get("result") or []
        for c in res:
            for it in c.get("items") or []:
                items.append({
                    "career_id": c.get("id"), "player_id": _g(it, "player", "id"),
                    "season_id": _g(it, "season", "id"), "season_name": _g(it, "season", "name"),
                    "season_year": _year(_g(it, "season", "name")),
                    "league_abbr": _g(it, "league", "abbr"), "league_name": _g(it, "league", "name"),
                    "team_id": _g(it, "team", "id"), "team_name": _g(it, "team", "fullName"),
                    "conference": _g(it, "team", "conference", "name"), "division": _g(it, "team", "division", "name"),
                })
        skip += len(res)
        if not res or skip >= (body.get("totalRecords") or 0):
            return items


def ingest_intl(from_year: int = 2014, to_year: int | None = None, workers: int = 4, refresh: bool = False,
                play_types: bool = True, careers: bool = True) -> dict:
    syn = SynergyClient()
    counts: dict[str, int] = defaultdict(int)
    comps = ingest_competitions(syn)
    counts["competitions"] = len(comps)
    key_of = dict(zip(comps["comp_id"], comps["comp_key"]))

    seasons = [s for s in syn.seasons(FIBA_WOMEN)
               if from_year <= (_year(s.get("name")) or 0) <= (to_year or 9999)]
    loads = query_df("SELECT season_id, comp_id, strftime(loaded_at, '%Y-%m-%d') AS loaded FROM syn_intl_loads")
    loaded_on = {} if refresh else {(r.season_id, r.comp_id): r.loaded for r in loads.itertuples()}
    done = set(loaded_on)
    today = pd.Timestamp.utcnow().strftime("%Y-%m-%d")
    with connect() as con:
        upsert_df(con, "syn_seasons", pd.DataFrame([{"season_id": s["id"], "league_id": FIBA_WOMEN, "name": s["name"],
                                                     "year": _year(s["name"])} for s in seasons]))

    for s in sorted(seasons, key=lambda s: s["name"]):
        sid, year = s["id"], _year(s["name"])
        games = _games(syn, sid, year)
        ran = sorted({g["comp_id"] for g in games if g["comp_id"] in key_of})
        # a competition already pulled is pulled again once it has games played since (a season still in progress)
        last_game: dict[str, str] = {}
        for g in games:
            d = g["game_date"]
            if d and d <= today and d > last_game.get(g["comp_id"], ""):
                last_game[g["comp_id"]] = d
        stale = {c for c in ran if (sid, c) in done and last_game.get(c, "") >= (loaded_on.get((sid, c)) or "9999")}
        todo = [c for c in ran if (sid, c) not in done or c in stale]
        print(f"[bold]{s['name']}[/bold]: {len(games)} games in {len(ran)} competitions, {len(todo)} to pull")

        def pull(cid: str, sid=sid, year=year):
            rows = [_box_row(b, sid, year, cid)
                    for b in syn.season_player_boxscores(sid, competitionDefinitionKey=key_of[cid])]
            return cid, rows

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(pull, todo))

        items = _careers(syn, sid) if careers else []
        team_of = {}
        for it in items:
            if it["season_id"] == sid and it["league_abbr"] == "NW":
                team_of[it["player_id"]] = (it["team_id"], it["team_name"])

        pt_rows = []
        if play_types and ((sid, "_play_types") not in done or stale):
            for pt in PLAY_TYPES:
                for r in syn.player_play_type_stats(sid, play_type=pt, defensive=False):
                    pid = _g(r, "player", "id")
                    team_of.setdefault(pid, (_g(r, "team", "id"), _g(r, "team", "fullName")))
                    st = r.get("stats") or {}
                    pt_rows.append({"player_id": pid, "season_id": sid, "play_type": pt,
                                    "possessions": st.get("possessions"), "ppp": st.get("ppp"),
                                    "time_pct": None if st.get("timePercent") is None else round(st["timePercent"] * 100, 2)})

        with connect() as con:  # short write so other processes can keep reading
            counts["games"] += upsert_df(con, "syn_intl_games", pd.DataFrame(games).dropna(subset=["game_id"]))
            for cid, rows in results:
                df = pd.DataFrame(rows)
                if not df.empty:
                    df = df.dropna(subset=["player_id"]).drop_duplicates(["player_id", "season_id", "comp_id"])
                    df["team_id"] = df["player_id"].map({p: t for p, (t, _) in team_of.items()})
                    df["team_name"] = df["player_id"].map({p: n for p, (_, n) in team_of.items()})
                    df["country"] = df["team_name"].map(country_of)
                    counts["box"] += upsert_df(con, "syn_intl_box", df)
                con.execute("INSERT OR REPLACE INTO syn_intl_loads VALUES (?, ?, ?, now())", [sid, cid, len(rows)])
            if items:
                ci = pd.DataFrame(items).dropna(subset=["career_id", "player_id", "season_id"])
                ci["team_id"] = ci["team_id"].fillna("")
                counts["career_items"] += upsert_df(con, "syn_intl_careers",
                                                    ci.drop_duplicates(["career_id", "player_id", "season_id", "team_id"]))
                # backfill team on rows loaded in earlier runs without it
                con.register("_tm", pd.DataFrame([(p, t, n) for p, (t, n) in team_of.items() if t],
                                                 columns=["player_id", "team_id", "team_name"]))
                con.execute("""UPDATE syn_intl_box b SET team_id = t.team_id, team_name = t.team_name
                               FROM _tm t WHERE b.player_id = t.player_id AND b.season_id = ? AND b.team_id IS NULL""", [sid])
            if pt_rows:
                counts["play_types"] += upsert_df(con, "syn_intl_play_types", pd.DataFrame(pt_rows).dropna(
                    subset=["player_id"]).drop_duplicates(["player_id", "season_id", "play_type"]))
                con.execute("INSERT OR REPLACE INTO syn_intl_loads VALUES (?, '_play_types', ?, now())", [sid, len(pt_rows)])
        print(f"  box rows {sum(len(r) for _, r in results)} · career items {len(items)} · play types {len(pt_rows)}")

    counts["split"] = split_multi_comp(syn, workers)
    with connect() as con:
        con.execute("""UPDATE syn_intl_box SET country = regexp_replace(trim(team_name), '(\\s*U\\s?-?\\d{2})?(\\s*\\(\\s*W\\s*\\)|\\s+W)?$', '')
                       WHERE team_name IS NOT NULL""")
        set_meta(con, "intl_last_ingest", pd.Timestamp.utcnow().isoformat())
        set_meta(con, "intl_international_juniors",
                 "men's club youth only (Adriatic U19, NBBL, Espoirs, ...): 0 of 3,725 careers include a women's league")
    out = dict(counts)
    print(out)
    return out


def _club_year(name: str | None) -> int | None:
    """Spring year of a club season: '2025-26' -> 2026, '2023-2024' -> 2024, '2024' -> 2024."""
    n = name or ""
    m = re.search(r"((?:19|20)\d{2})\s*-\s*(\d{2,4})", n)
    if m:
        return int(m.group(1)) + 1
    return _year(n)


def ingest_clubs(from_year: int = 2021, refresh: bool = False) -> dict:
    """Club season lines ("International Women") for everyone in syn_intl_careers.

    One season boxscore pull covers the whole league (a few thousand rows); only FIBA players are kept.
    Finished seasons are pulled once; the two most recent are pulled again on every run."""
    syn = SynergyClient()
    seasons = [{"id": s["id"], "name": s.get("name"), "year": _club_year(s.get("name"))} for s in syn.seasons(INTL_WOMEN)]
    seasons = sorted([s for s in seasons if (s["year"] or 0) >= from_year], key=lambda s: (s["year"], s["name"] or ""))
    live = {s["id"] for s in seasons[-2:]}
    done = set() if refresh else set(query_df("SELECT season_id FROM syn_intl_loads WHERE comp_id = '_club'")["season_id"])
    counts = {"seasons": 0, "rows": 0}
    for s in seasons:
        if s["id"] in done and s["id"] not in live:
            continue
        teams = query_df("""SELECT player_id, string_agg(DISTINCT team_name, ' / ') AS team_name FROM syn_intl_careers
                            WHERE season_id = ? AND team_name IS NOT NULL GROUP BY 1""", [s["id"]])
        if teams.empty:
            print(f"[bold]{s['name']}[/bold]: no FIBA players in this club season")
            continue
        team_of = dict(zip(teams["player_id"], teams["team_name"]))
        rows = []
        for b in syn.season_player_boxscores(s["id"]):
            pid = _g(b, "player", "id")
            if pid in team_of:
                r = _box_row(b, s["id"], s["year"], "")
                del r["comp_id"]
                rows.append({**r, "season_name": s["name"], "league_abbr": "IW", "team_name": team_of[pid]})
        df = pd.DataFrame(rows)
        with connect() as con:
            if not df.empty:
                counts["rows"] += upsert_df(con, "syn_intl_club_box", df.drop_duplicates(["player_id", "season_id"]))
            con.execute("INSERT OR REPLACE INTO syn_intl_loads VALUES (?, '_club', ?, now())", [s["id"], len(rows)])
            set_meta(con, "intl_clubs_last_ingest", pd.Timestamp.utcnow().isoformat())
        counts["seasons"] += 1
        print(f"[bold]{s['name']}[/bold]: {len(rows)} club lines for FIBA players")
    print(counts)
    return counts


def split_multi_comp(syn: SynergyClient | None = None, workers: int = 4) -> int:
    """Re-pull per player+competition for every (player, season) listed under more than one competition."""
    syn = syn or SynergyClient()
    with connect():  # apply schema (adds the `split` column to older databases)
        pass
    todo = query_df("""
        SELECT b.player_id, b.season_id, b.season_year, b.comp_id, c.comp_key FROM syn_intl_box b
        JOIN syn_intl_competitions c USING (comp_id)
        WHERE (b.player_id, b.season_id) IN (SELECT player_id, season_id FROM syn_intl_box GROUP BY ALL HAVING count(*) > 1)
          AND b.split IS NOT TRUE""")
    print(f"multi-competition player-seasons to split: {len(todo)} rows")
    if todo.empty:
        return 0

    def pull(r):
        try:
            body = syn.get(f"/api/seasons/{r.season_id}/players/{r.player_id}/boxscore", competitionDefinitionKey=r.comp_key)
        except Exception:  # noqa: BLE001 - leave unsplit; the next run retries
            return None
        d = body.get("data", body) if isinstance(body, dict) else {}
        d = d.get("data", d) if isinstance(d, dict) else {}
        row = _box_row(d or {}, r.season_id, r.season_year, r.comp_id)
        row["player_id"] = r.player_id
        return row

    n = 0
    recs = list(todo.itertuples())
    for i in range(0, len(recs), 500):  # write in chunks so a stop loses little
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = [r for r in pool.map(pull, recs[i:i + 500]) if r]
        if not rows:
            continue
        df = pd.DataFrame(rows)
        cols = [c for c in df.columns if c not in ("player_id", "season_id", "comp_id", "season_year", "name")]
        with connect() as con:
            con.register("_sp", df)
            con.execute(f"""UPDATE syn_intl_box b SET {', '.join(f'{c} = s.{c}' for c in cols)}, split = TRUE
                            FROM _sp s WHERE b.player_id = s.player_id AND b.season_id = s.season_id
                            AND b.comp_id = s.comp_id""")
            con.execute("DELETE FROM syn_intl_box WHERE split AND coalesce(games, 0) = 0")
        n += len(rows)
        print(f"  split {n}/{len(recs)}")
    return n


def probe_international_juniors() -> dict:
    """Count which leagues appear in International Juniors careers (women's leagues would be NW/CW/IW/...)."""
    syn = SynergyClient()
    leagues: dict[str, int] = defaultdict(int)
    n, skip = 0, 0
    while True:
        body = syn.get("/api/playerCareers", leagueId=INTL_JUNIORS, skip=skip, take=512)
        res = body.get("result") or []
        for c in res:
            n += 1
            for abbr in {_g(i, "league", "abbr") for i in c.get("items") or []}:
                leagues[abbr] += 1
        skip += len(res)
        if not res or skip >= (body.get("totalRecords") or 0):
            break
    women = {k: v for k, v in leagues.items() if k in {"NW", "CW", "IW", "W", "WJC", "NGL", "HSG"}}
    return {"careers": n, "womens_league_careers": women, "top_leagues": dict(sorted(leagues.items(), key=lambda kv: -kv[1])[:10])}
