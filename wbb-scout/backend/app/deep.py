"""Deep player + team analytics on Synergy possession events (court coordinates), full box
scores, defensive play types, comps and projections.

Events reference per-school Synergy player ids; pages use the stitched career (person) id,
so every player query first expands person -> all of her Synergy ids.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from app.db import query_df
from app.teams import _stamp

ZONES = ["Rim", "Paint", "Mid-range", "Corner 3", "Above-break 3"]
CLUTCH = "quarter >= 4 AND clock <= 3000 AND abs(score_diff) <= 5"  # last 5:00 of the 4th/OT, within 5
BIN = 30  # court bin size in tenths of a foot (3 ft)


def _season_id(year: int) -> str | None:
    s = query_df("SELECT season_id FROM syn_seasons WHERE year = ?", [year])
    return None if s.empty else s["season_id"].iloc[0]


def person_ids(person_id: str) -> list[str]:
    ids = query_df("""SELECT player_id FROM syn_player_map WHERE career_id = (
                        SELECT coalesce(max(career_id), ?) FROM syn_player_map WHERE player_id = ? OR career_id = ?)""",
                   [person_id, person_id, person_id])["player_id"].tolist()
    return sorted(set(ids) | {person_id})


def _in(ids: list[str]) -> str:
    return ",".join("'" + i.replace("'", "") + "'" for i in ids) or "''"


def _rate(made, att):
    return None if not att else round(float(made) / float(att), 4)


# ---------------------------------------------------------------------------
# D1 baselines (per season)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=16)
def _d1_zones(year: int, _s: float) -> pd.DataFrame:
    sid = _season_id(year)
    return query_df(f"""SELECT shot_zone, count(*) AS fga, avg(made::INT) AS fg, avg(points) AS pps, avg(shot_quality) AS sq,
                               count(*) * 1.0 / sum(count(*)) OVER () AS share
                        FROM syn_events WHERE season_id = '{sid}' AND fga AND NOT heave GROUP BY 1""").set_index("shot_zone")


def d1_zones(year: int) -> pd.DataFrame:
    return _d1_zones(year, _stamp())


def _zone_table(where: str, year: int) -> list[dict]:
    z = query_df(f"""SELECT shot_zone, count(*) AS fga, sum(made::INT) AS fgm, sum(points) AS pts, avg(shot_quality) AS sq
                     FROM syn_events WHERE {where} AND fga AND NOT heave GROUP BY 1""").set_index("shot_zone")
    d1 = d1_zones(year)
    total = z["fga"].sum() if not z.empty else 0
    out = []
    for zn in ZONES:
        r = z.loc[zn] if zn in z.index else None
        fga = int(r["fga"]) if r is not None else 0
        out.append({
            "zone": zn, "fga": fga, "share": _rate(fga, total), "fg": _rate(r["fgm"], fga) if r is not None else None,
            "pps": _rate(r["pts"], fga) if r is not None else None,
            "xpps": None if r is None or pd.isna(r["sq"]) else round(float(r["sq"]), 3),
            "d1_share": None if zn not in d1.index else round(float(d1.loc[zn, "share"]), 4),
            "d1_fg": None if zn not in d1.index else round(float(d1.loc[zn, "fg"]), 4),
            "d1_pps": None if zn not in d1.index else round(float(d1.loc[zn, "pps"]), 3),
        })
    return out


def _bins(where: str) -> list[dict]:
    b = query_df(f"""SELECT round(shot_x / {BIN}) * {BIN} bx, round(shot_y / {BIN}) * {BIN} by_,
                            count(*) AS n, sum(made::INT) AS made, sum(points) AS pts
                     FROM syn_events WHERE {where} AND fga AND NOT heave AND shot_y <= 420 GROUP BY 1, 2""")
    return [{"x": float(r.bx), "y": float(r.by_), "n": int(r.n), "fg": round(r.made / r.n, 3), "pps": round(r.pts / r.n, 3)}
            for r in b.itertuples()]


def _splits(where: str) -> list[dict]:
    """Shot diet + situational splits for a set of offensive events."""
    q = query_df(f"""SELECT
        count(*) FILTER (WHERE possession) AS poss, sum(points) FILTER (WHERE possession) AS pts,
        count(*) FILTER (WHERE fga) AS fga, sum(points) FILTER (WHERE fga) fga_pts,
        count(*) FILTER (WHERE fga AND catch_shoot) AS cs, sum(points) FILTER (WHERE fga AND catch_shoot) AS cs_pts,
        count(*) FILTER (WHERE fga AND off_dribble AND NOT catch_shoot) AS od, sum(points) FILTER (WHERE fga AND off_dribble AND NOT catch_shoot) AS od_pts,
        count(*) FILTER (WHERE fga AND guarded) AS gd, sum(points) FILTER (WHERE fga AND guarded) AS gd_pts,
        count(*) FILTER (WHERE fga AND open) AS op, sum(points) FILTER (WHERE fga AND open) AS op_pts,
        count(*) FILTER (WHERE possession AND (pick_and_roll OR play_type IN ('PandRBallHandler', 'PandRRollMan'))) AS pnr, sum(points) FILTER (WHERE possession AND (pick_and_roll OR play_type IN ('PandRBallHandler', 'PandRRollMan'))) AS pnr_pts,
        count(*) FILTER (WHERE possession AND vs_zone) AS zn, sum(points) FILTER (WHERE possession AND vs_zone) AS zn_pts,
        count(*) FILTER (WHERE possession AND NOT vs_zone) AS mn, sum(points) FILTER (WHERE possession AND NOT vs_zone) AS mn_pts,
        count(*) FILTER (WHERE possession AND vs_press) AS pr, sum(points) FILTER (WHERE possession AND vs_press) AS pr_pts,
        count(*) FILTER (WHERE possession AND play_type = 'Transition') AS tr, sum(points) FILTER (WHERE possession AND play_type = 'Transition') AS tr_pts,
        count(*) FILTER (WHERE possession AND ato) AS ato, sum(points) FILTER (WHERE possession AND ato) AS ato_pts,
        count(*) FILTER (WHERE possession AND (sob OR eob)) AS ob, sum(points) FILTER (WHERE possession AND (sob OR eob)) AS ob_pts,
        count(*) FILTER (WHERE possession AND short_clock) AS sc, sum(points) FILTER (WHERE possession AND short_clock) AS sc_pts,
        count(*) FILTER (WHERE possession AND {CLUTCH}) AS cl, sum(points) FILTER (WHERE possession AND {CLUTCH}) AS cl_pts,
        count(*) FILTER (WHERE possession AND turnover) AS tov,
        count(*) FILTER (WHERE possession AND fta > 0) AS ftt
      FROM syn_events WHERE {where}""").iloc[0].fillna(0)
    rows = [("All possessions", "poss", "pts", "ppp"), ("Catch & shoot", "cs", "cs_pts", "pps"),
            ("Off the dribble", "od", "od_pts", "pps"), ("Guarded shots", "gd", "gd_pts", "pps"),
            ("Open shots", "op", "op_pts", "pps"), ("Pick & roll", "pnr", "pnr_pts", "ppp"),
            ("Transition", "tr", "tr_pts", "ppp"), ("vs man", "mn", "mn_pts", "ppp"), ("vs zone", "zn", "zn_pts", "ppp"),
            ("vs press", "pr", "pr_pts", "ppp"), ("After timeout", "ato", "ato_pts", "ppp"),
            ("Out of bounds plays", "ob", "ob_pts", "ppp"), ("Short clock", "sc", "sc_pts", "ppp"),
            ("Clutch (last 5:00, ±5)", "cl", "cl_pts", "ppp")]
    out = [{"label": lab, "n": int(q[n]), "value": _rate(q[p], q[n]), "unit": u} for lab, n, p, u in rows]
    out.append({"label": "Turnover rate", "n": int(q["poss"]), "value": _rate(q["tov"], q["poss"]), "unit": "pct"})
    out.append({"label": "Free-throw trip rate", "n": int(q["poss"]), "value": _rate(q["ftt"], q["poss"]), "unit": "pct"})
    return out


# ---------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------

BOX_RATES = {"points": "Points", "total_reb": "Rebounds", "off_reb": "Off. rebounds", "assists": "Assists",
             "steals": "Steals", "blocks": "Blocks", "turnovers": "Turnovers", "fouls": "Fouls"}


@lru_cache(maxsize=4)
def _box_all(_s: float) -> pd.DataFrame:
    if not _has("syn_player_box"):
        return pd.DataFrame()
    b = query_df("SELECT * FROM syn_player_box")
    if b.empty:
        return b
    b["minutes"] = b.get("seconds_played", 0) / 60
    b = b[b["minutes"] > 0].copy()
    for k in BOX_RATES:
        if k in b:
            b[f"{k}_p40"] = b[k] / b["minutes"] * 40
    b["ts"] = b["points"] / (2 * (b["fg_attempt"] + 0.44 * b["ft_attempt"])).replace(0, np.nan)
    b["efg"] = (b["fg_made"] + 0.5 * b["shot3made"]) / b["fg_attempt"].replace(0, np.nan)
    b["three_rate"] = b["shot3attempt"] / b["fg_attempt"].replace(0, np.nan)
    b["ft_rate"] = b["ft_attempt"] / b["fg_attempt"].replace(0, np.nan)
    b["ast_to"] = b["assists"] / b["turnovers"].replace(0, np.nan)
    rot = b["minutes"] >= 200
    for c in [f"{k}_p40" for k in BOX_RATES] + ["ts", "efg", "three_rate", "ft_rate", "ast_to", "ppp"]:
        if c in b:
            b[f"{c}_pct"] = b[c].where(rot).groupby(b["season_year"]).rank(pct=True) * 100
    return b


def player_deep(person_id: str, season_year: int | None = None) -> dict:
    ids = person_ids(person_id)
    seasons = query_df(f"""SELECT DISTINCT s.year FROM syn_events e JOIN syn_seasons s USING (season_id)
                           WHERE e.o_player_id IN ({_in(ids)}) AND e.fga ORDER BY 1""")["year"].tolist()
    if not seasons:
        return {"seasons": [], "season_year": None}
    y = season_year if season_year in seasons else seasons[-1]
    sid = _season_id(y)
    off = f"season_id = '{sid}' AND o_player_id IN ({_in(ids)})"
    dfn = f"season_id = '{sid}' AND d_player_id IN ({_in(ids)})"

    shots = query_df(f"""SELECT shot_x AS x, shot_y AS y, made, three, shot_zone AS zone, round(shot_quality, 3) AS q, shot_dist AS d
                         FROM syn_events WHERE {off} AND fga AND NOT heave AND shot_y <= 470""")
    sm = query_df(f"""SELECT count(*) AS fga, sum(points) AS pts, avg(shot_quality) AS xpps FROM syn_events
                      WHERE {off} AND fga AND NOT heave""").iloc[0]
    games = query_df(f"""SELECT game_date, any_value(defense_name) AS opp, count(*) FILTER (WHERE possession) AS poss,
                                sum(points) AS pts, count(*) FILTER (WHERE fga) AS fga, sum(made::INT) AS fgm,
                                sum((three AND made)::INT) AS fg3m, count(*) FILTER (WHERE turnover) AS tov
                         FROM syn_events WHERE {off} GROUP BY 1 ORDER BY 1""")
    defense = query_df(f"""SELECT play_type, count(*) AS poss, sum(points) AS pts, count(*) FILTER (WHERE fga) AS fga,
                                  sum(made::INT) AS fgm, count(*) FILTER (WHERE turnover) AS tov
                           FROM syn_events WHERE {dfn} AND possession GROUP BY 1 ORDER BY 2 DESC""")
    d_tot = defense[["poss", "pts", "fga", "fgm", "tov"]].sum() if not defense.empty else None
    d1_def = query_df(f"""SELECT sum(points) * 1.0 / count(*) AS ppp FROM syn_events
                          WHERE season_id = '{sid}' AND possession AND d_player_id IS NOT NULL""")["ppp"].iloc[0]

    pt = query_df(f"""SELECT play_type, defensive, sum(possessions) AS poss, sum(possessions * ppp) / nullif(sum(possessions), 0) AS ppp,
                             sum(time_pct) AS time_pct, min(ppp_rank) AS ppp_rank
                      FROM syn_play_types WHERE player_id IN ({_in(ids)}) AND season_id = '{sid}' GROUP BY 1, 2""")

    box = _box_all(_stamp())
    brow = pd.DataFrame() if box.empty else \
        box[(box["player_id"].isin(ids)) & (box["season_year"] == y)].sort_values("minutes", ascending=False)
    rates = []
    if not brow.empty:
        b = brow.iloc[0]
        for k, lab in BOX_RATES.items():
            if f"{k}_p40" in b:
                rates.append({"label": f"{lab} / 40", "value": b[f"{k}_p40"], "pct": b.get(f"{k}_p40_pct"),
                              "lower_better": k in ("turnovers", "fouls")})
        for k, lab in [("ts", "True shooting"), ("efg", "Effective FG"), ("three_rate", "3PA rate"),
                       ("ft_rate", "FT rate"), ("ast_to", "Assist / TO")]:
            rates.append({"label": lab, "value": b.get(k), "pct": b.get(f"{k}_pct"), "lower_better": False})

    proj = query_df(f"SELECT * FROM syn_projections WHERE player_id IN ({_in(ids)}) AND season_id = '{sid}'") \
        if _has("syn_projections") else pd.DataFrame()

    return {
        "seasons": seasons, "season_year": y,
        "shots": shots.to_dict("records"),
        "bins": _bins(off),
        "zones": _zone_table(off, y),
        "shot_making": {"fga": int(sm["fga"] or 0), "pps": _rate(sm["pts"], sm["fga"]),
                        "xpps": None if pd.isna(sm["xpps"]) else round(float(sm["xpps"]), 3),
                        "making": None if pd.isna(sm["xpps"]) or not sm["fga"] else round(float(sm["pts"]) / float(sm["fga"]) - float(sm["xpps"]), 3)},
        "splits": _splits(off),
        "games": games.to_dict("records"),
        "defense": {
            "total": None if d_tot is None else {"poss": int(d_tot["poss"]), "ppp": _rate(d_tot["pts"], d_tot["poss"]),
                                                 "fg": _rate(d_tot["fgm"], d_tot["fga"]), "tov": _rate(d_tot["tov"], d_tot["poss"]),
                                                 "d1_ppp": None if pd.isna(d1_def) else round(float(d1_def), 3)},
            "by_play_type": [{"play_type": r.play_type, "poss": int(r.poss), "ppp": _rate(r.pts, r.poss)} for r in defense.itertuples()],
        },
        "play_types": pt.to_dict("records"),
        "rates": rates,
        "projection": None if proj.empty else proj.iloc[0].dropna().to_dict(),
    }


def _has(table: str) -> bool:
    return not query_df("SELECT 1 FROM information_schema.tables WHERE table_name = ?", [table]).empty


# ---------------------------------------------------------------------------
# Comps
# ---------------------------------------------------------------------------

@lru_cache(maxsize=2)
def _comp_matrix(_s: float):
    from app.analytics import views

    v = views()
    s = v.seasons[v.seasons["minutes"] >= 200].copy()
    pt = v.play_types[~v.play_types["defensive"].astype(bool)]
    mix = pt.pivot_table(index=["player_id", "season_id"], columns="play_type", values="time_pct", aggfunc="sum").fillna(0)
    zones = query_df("""SELECT m.career_id, e.o_player_id, e.season_id, e.shot_zone, count(*) AS n
                        FROM syn_events e LEFT JOIN syn_player_map m ON m.player_id = e.o_player_id
                        WHERE e.fga AND NOT e.heave GROUP BY 1, 2, 3, 4""")
    zones["player_id"] = zones["career_id"].fillna(zones["o_player_id"])
    zw = zones.pivot_table(index=["player_id", "season_id"], columns="shot_zone", values="n", aggfunc="sum").fillna(0)
    zw = zw.div(zw.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    s = s.set_index(["player_id", "season_id"])
    feat = pd.DataFrame(index=s.index)
    for c in ["off_reb", "def_reb", "assists", "steals", "blocks", "turnovers", "points"]:
        feat[f"{c}_p40"] = s[c] / s["minutes"] * 40
    feat["usage"] = s["usage_proxy"]
    feat["ppp"] = s["ppp"]
    feat = feat.join(mix / 100, how="left").join(zw, how="left").fillna(0)
    z = (feat - feat.mean()) / feat.std(ddof=0).replace(0, 1)
    weights = pd.Series(1.0, index=z.columns)
    weights[[c for c in z.columns if c in ZONES]] = 1.3          # shot diet
    weights[[c for c in z.columns if c in mix.columns]] = 1.2     # how she gets her offense
    z = z * weights
    norm = np.linalg.norm(z.values, axis=1, keepdims=True)
    unit = z.values / np.where(norm == 0, 1, norm)
    meta = s[["name", "team_name", "season_year", "offensive_role", "cis_pct", "minutes"]].reindex(z.index)
    return unit, z.index, meta


def statistical_comps(person_id: str, season_year: int, k: int = 12, historical: bool = True) -> list[dict]:
    """Nearest player-seasons by play-type mix, shot diet, per-40 box, usage and efficiency.

    historical=True only searches earlier seasons, so every comp has a known "what happened next".
    """
    from app.analytics import views

    unit, idx, meta = _comp_matrix(_stamp())
    sid = _season_id(season_year)
    if (person_id, sid) not in idx:
        return []
    i = idx.get_loc((person_id, sid))
    sims = unit @ unit[i]
    order = np.argsort(-sims)
    seasons = views().seasons
    nxt = seasons.set_index(["player_id", "season_year"])[["cis_pct", "team_name"]]
    out, seen = [], {person_id}
    for j in order:
        pid, _ = idx[j]
        if pid in seen:
            continue
        seen.add(pid)
        m = meta.iloc[j]
        if historical and m["season_year"] >= season_year:
            continue
        if not historical and m["season_year"] != season_year:
            continue
        later = nxt.loc[pid] if pid in nxt.index.get_level_values(0) else None
        after = None
        if later is not None:
            fut = later[later.index > m["season_year"]]
            if not fut.empty:
                after = {"seasons": len(fut), "best_cis_pct": float(fut["cis_pct"].max()),
                         "next_team": fut.iloc[0]["team_name"]}
        out.append({"player_id": pid, "name": m["name"], "team": m["team_name"], "season_year": int(m["season_year"]),
                    "role": m["offensive_role"], "cis_pct": m["cis_pct"], "similarity": round(float(sims[j]) * 100, 1),
                    "after": after})
        if len(out) >= k:
            break
    return out


def synergy_comps(person_id: str, season_year: int) -> list[dict]:
    ids = person_ids(person_id)
    sid = _season_id(season_year)
    c = query_df(f"""SELECT c.category, c.comp_name, c.comp_season, c.comp_league, c.score, c.rank,
                            coalesce(m.career_id, c.comp_player_id) AS comp_person
                     FROM syn_comps c LEFT JOIN syn_player_map m ON m.player_id = c.comp_player_id
                     WHERE c.player_id IN ({_in(ids)}) AND c.season_id = '{sid}' ORDER BY c.category, c.rank""")
    out = []
    for cat, g in c.groupby("category"):
        out.append({"category": cat, "comps": g.head(6).drop(columns="category").to_dict("records")})
    return out


# ---------------------------------------------------------------------------
# Team
# ---------------------------------------------------------------------------

def team_deep(team_id: str, season_year: int) -> dict:
    sid = _season_id(season_year)
    off = f"season_id = '{sid}' AND offense_id = '{team_id}'"
    dfn = f"season_id = '{sid}' AND defense_id = '{team_id}'"
    loaded = query_df(f"SELECT count(*) AS n FROM syn_events WHERE {off}")["n"].iloc[0]
    if not loaded:
        from app.etl.ingest_events import ensure_team_events
        ensure_team_events(team_id, sid)

    adj = query_df(f"SELECT * FROM syn_team_adjusted WHERE season_year = {season_year}") if _has("syn_team_adjusted") else pd.DataFrame()
    factors = []
    if not adj.empty and "team_id" in adj and team_id in set(adj["team_id"]):
        row = adj[adj["team_id"] == team_id].iloc[0]
        spec = [("Effective FG%", "offensive_fg_percent_effective", "defensive_fg_percent_effective", True),
                ("Turnover %", "offensive_turnover_percent", "defensive_turnover_percent", False),
                ("FT rate", "offensive_ft_percent", "defensive_ft_percent", True),
                ("3P%", "offensive3points_percent", "defensive3points_percent", True),
                ("Shot quality (xPPS)", "offensive_shot_quality", "defensive_shot_quality", True),
                ("Points / possession", "offensive_points_per_possession", "defensive_points_per_possession", True)]
        for lab, o, d, hi in spec:
            if o not in adj or d not in adj:
                continue
            o_pct = adj[o].rank(pct=True, ascending=hi)[row.name] * 100
            d_pct = adj[d].rank(pct=True, ascending=not hi)[row.name] * 100
            factors.append({"label": lab, "off": row[o], "off_pct": o_pct, "def": row[d], "def_pct": d_pct,
                            "d1": adj[o].mean()})

    usage = query_df(f"""SELECT avg(vs_zone::INT) AS zone_rate, avg(vs_press::INT) AS press_rate
                         FROM syn_events WHERE {dfn} AND possession""").iloc[0]
    d1_usage = query_df(f"""SELECT defense_id, avg(vs_zone::INT) AS z, avg(vs_press::INT) AS p FROM syn_events
                            WHERE season_id = '{sid}' AND possession GROUP BY 1""")

    lineups = query_df(f"""SELECT lineup, count(*) AS poss, sum(points) AS pts, count(*) FILTER (WHERE turnover) AS tov,
                                  count(*) FILTER (WHERE fga) AS fga, sum(made::INT) AS fgm, sum((made AND three)::INT) AS fg3m
                           FROM syn_events WHERE {off} AND possession AND lineup IS NOT NULL
                           GROUP BY 1 HAVING count(*) >= 40 ORDER BY poss DESC LIMIT 15""")
    names = query_df(f"""SELECT DISTINCT o_player_id AS id, o_player AS name FROM syn_events WHERE {off} AND o_player_id IS NOT NULL""")
    nm = dict(zip(names["id"], names["name"]))
    lineup_rows = [{"players": [nm.get(i, "?") for i in r.lineup.split(",")], "poss": int(r.poss), "ppp": _rate(r.pts, r.poss),
                    "efg": None if not r.fga else round((r.fgm + 0.5 * r.fg3m) / r.fga, 3), "tov": _rate(r.tov, r.poss)}
                   for r in lineups.itertuples()]

    onoff = query_df(f"""WITH p AS (SELECT lineup, points, turnover FROM syn_events WHERE {off} AND possession AND lineup IS NOT NULL),
                              ids AS (SELECT DISTINCT unnest(string_split(lineup, ',')) AS id FROM p)
                         SELECT ids.id, count(*) FILTER (WHERE contains(p.lineup, ids.id)) AS on_poss,
                                sum(points) FILTER (WHERE contains(p.lineup, ids.id)) AS on_pts,
                                count(*) FILTER (WHERE NOT contains(p.lineup, ids.id)) AS off_poss,
                                sum(points) FILTER (WHERE NOT contains(p.lineup, ids.id)) AS off_pts
                         FROM ids, p GROUP BY 1 HAVING count(*) FILTER (WHERE contains(p.lineup, ids.id)) >= 100
                         ORDER BY on_poss DESC""")
    onoff_rows = [{"name": nm.get(r.id, r.id), "on_poss": int(r.on_poss), "on_ppp": _rate(r.on_pts, r.on_poss),
                   "off_poss": int(r.off_poss), "off_ppp": _rate(r.off_pts, r.off_poss),
                   "diff": None if not r.off_poss else round(r.on_pts / r.on_poss - r.off_pts / r.off_poss, 3)}
                  for r in onoff.itertuples()]

    games = query_df(f"""WITH o AS (SELECT game_id, any_value(game_date) AS d, any_value(defense_name) AS opp, any_value(defense_id) AS opp_id,
                                           count(*) FILTER (WHERE possession) AS poss, sum(points) AS pts
                                    FROM syn_events WHERE {off} GROUP BY 1),
                              x AS (SELECT game_id, count(*) FILTER (WHERE possession) AS poss, sum(points) AS pts
                                    FROM syn_events WHERE {dfn} GROUP BY 1)
                         SELECT o.d AS game_date, o.opp, o.opp_id, o.poss, o.pts, x.poss AS opp_poss, x.pts AS opp_pts
                         FROM o LEFT JOIN x USING (game_id) ORDER BY 1""")

    def pct_rank(series: pd.Series, val: float, high_good: bool = True) -> float | None:
        if val is None or pd.isna(val):
            return None
        return float((series < val).mean() * 100 if high_good else (series > val).mean() * 100)

    return {
        "season_year": season_year,
        "zones_off": _zone_table(off, season_year), "zones_def": _zone_table(dfn, season_year),
        "bins_off": _bins(off), "bins_def": _bins(dfn),
        "splits_off": _splits(off), "splits_def": _splits(dfn),
        "factors": factors,
        "defense_usage": {"zone_rate": usage["zone_rate"], "zone_pct": pct_rank(d1_usage["z"], usage["zone_rate"]),
                          "press_rate": usage["press_rate"], "press_pct": pct_rank(d1_usage["p"], usage["press_rate"])},
        "lineups": lineup_rows, "on_off": onoff_rows,
        "games": games.to_dict("records"),
    }
