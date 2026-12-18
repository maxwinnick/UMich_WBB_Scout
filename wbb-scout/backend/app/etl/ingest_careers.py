"""Synergy player careers: stitch a person's per-school player ids together, and pull her AAU history.

Synergy issues a new player id when a player changes schools (Angel Reese is one id at Maryland and
another at LSU). /playerCareers/findByPlayer/{id} returns one career that lists every
(id, team, season, league) for that person, including grassroots circuits (Nike Girls EYBL, ...) and the WNBA.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from rich import print

from app.db import connect, query_df, upsert_df
from app.sources.synergy import SynergyClient

COLLEGE_LEAGUES = {"CW"}
PRO_LEAGUES = {"W"}


def _year(name: str | None) -> int | None:
    ys = [int(y) for y in re.findall(r"(?:19|20)\d{2}", name or "")]
    return max(ys) if ys else None


def ingest_careers(workers: int = 16, refresh: bool = False) -> dict:
    pids = query_df("SELECT DISTINCT player_id FROM syn_player_seasons WHERE player_id NOT LIKE 'demo-%'")["player_id"]
    if not refresh:
        done = set(query_df("SELECT player_id FROM syn_player_map")["player_id"])
        pids = [p for p in pids if p not in done]
    print(f"careers to fetch: {len(pids)}")
    syn = SynergyClient()
    syn._access_token()

    def fetch(pid: str):
        try:
            return pid, syn.get(f"/api/playerCareers/findByPlayer/{pid}")
        except Exception as e:  # noqa: BLE001 - keep going; unmapped ids fall back to themselves
            return pid, {"_error": str(e)[:200]}

    items, mapping, errors = [], [], 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, p) for p in pids]
        for n, fut in enumerate(as_completed(futures), 1):
            pid, c = fut.result()
            if not isinstance(c, dict) or "_error" in c or not c.get("id"):
                errors += 1
                mapping.append({"player_id": pid, "career_id": pid})
                continue
            cid = c["id"]
            ids = {pid}
            for it in c.get("items") or []:
                ipid = (it.get("player") or {}).get("id")
                ids.add(ipid)
                items.append({
                    "career_id": cid, "player_id": ipid, "season_name": (it.get("season") or {}).get("name"),
                    "season_year": _year((it.get("season") or {}).get("name")),
                    "league_abbr": (it.get("league") or {}).get("abbr"), "league_name": (it.get("league") or {}).get("name"),
                    "team_id": (it.get("team") or {}).get("id"), "team_name": (it.get("team") or {}).get("fullName"),
                    "circuit": ((it.get("team") or {}).get("division") or {}).get("name"),
                })
            mapping += [{"player_id": i, "career_id": cid} for i in ids if i]
            if n % 2000 == 0:
                print(f"  {n}/{len(pids)}")

    with connect() as con:
        upsert_df(con, "syn_player_map", pd.DataFrame(mapping).drop_duplicates("player_id"))
        if items:
            df = pd.DataFrame(items).drop_duplicates(["career_id", "player_id", "season_name", "team_id"])
            con.register("_ci", df)
            con.execute("DELETE FROM syn_career_items WHERE career_id IN (SELECT DISTINCT career_id FROM _ci)")
            con.execute("INSERT INTO syn_career_items SELECT * FROM _ci")
    out = {"fetched": len(pids), "errors": errors, "career_items": len(items)}
    print(out)
    return out
