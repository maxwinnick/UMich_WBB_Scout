"""Team play-type stats (offense + defense) per season -> how each team plays.

One call per (season, play type, side), league-wide; we keep NCAA DI teams.
"""

from __future__ import annotations

import pandas as pd
from rich import print

from app.db import connect, query_df, upsert_df
from app.etl.ingest_synergy import D1_BODY_NAME, PLAY_TYPES, _g
from app.sources.synergy import SynergyClient


def ingest_team_play_types(season_ids: list[str] | None = None) -> int:
    syn = SynergyClient()
    seasons = query_df("SELECT season_id, year FROM syn_seasons ORDER BY year")
    if season_ids:
        seasons = seasons[seasons["season_id"].isin(season_ids)]
    total = 0
    for sid, year in seasons.itertuples(index=False):
        rows = []
        for defensive in (False, True):
            for pt in PLAY_TYPES:
                for r in syn.paginate(f"/api/seasons/{sid}/events/reports/teamplaytypestats",
                                      playType=pt, defensive=defensive):
                    if _g(r, "team", "conference", "name") != D1_BODY_NAME:
                        continue
                    st = r.get("stats") or {}
                    rows.append({
                        "team_id": _g(r, "team", "id"), "season_id": sid, "play_type": pt, "defensive": defensive,
                        "games": st.get("gp"), "possessions": st.get("possessions"), "points": st.get("points"),
                        "time_pct": None if st.get("timePercent") is None else round(st["timePercent"] * 100, 2),
                        "ppp": st.get("ppp"), "ppp_rank": st.get("pppRank"),
                        "efg": st.get("fgPercentEffective"), "fga": st.get("fgAttempt"), "fg3a": st.get("shot3Attempt"),
                        "fta": st.get("ftAttempt"), "turnovers": st.get("turnover"),
                    })
        df = pd.DataFrame(rows).drop_duplicates(["team_id", "season_id", "play_type", "defensive"])
        with connect() as con:
            total += upsert_df(con, "syn_team_play_types", df)
        print(f"{year}: {len(df)} team play-type rows")
    return total
