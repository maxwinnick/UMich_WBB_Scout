"""Coaching staffs, coach careers, the carousel, coaching trees and coach impact."""

from __future__ import annotations

from collections import deque

import pandas as pd
from fastapi import APIRouter, HTTPException

from app.api.util import clean
from app.db import query_df

router = APIRouter(prefix="/api/coaches", tags=["coaches"])

MOVE_KINDS = ("hire_hc", "promotion", "lateral", "departure", "new_to_d1", "returned")


def _tm() -> pd.DataFrame:
    from app.coaches_impact import teams

    return teams()


def _brand(df: pd.DataFrame, col: str, prefix: str) -> pd.DataFrame:
    """Attach <prefix>_name/_logo/_color/_lat/_lon for a team-id column."""
    t = _tm()
    keep = [c for c in ("name", "logo", "color", "lat", "lon", "conference") if c in t]
    t = t[["team_id", *keep]].rename(columns={"team_id": "_tid", **{c: f"{prefix}_{c}" for c in keep}})
    if df.empty:
        return df.assign(**{f"{prefix}_{c}": None for c in keep})
    return df.merge(t, left_on=col, right_on="_tid", how="left").drop(columns="_tid")


def _records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict("records")


@router.get("")
def directory(q: str | None = None, title: str | None = None, team_id: str | None = None, active: bool = True,
              limit: int = 300):
    """Coach directory: current role, head-coach years, schools."""
    sql = "SELECT * FROM coaches WHERE 1=1"
    params: list = []
    if active:
        sql += " AND last_seen = (SELECT max(season_year) FROM staff_resolved)"
    if title:
        sql += " AND current_title_norm = ?"
        params.append(title)
    if team_id:
        sql += " AND current_team_id = ?"
        params.append(team_id)
    if q:
        sql += " AND lower(name) LIKE ?"
        params.append(f"%{q.lower()}%")
    sql += " ORDER BY head_coach_years DESC, n_schools DESC, name LIMIT ?"
    params.append(limit)
    df = query_df(sql, params)
    df = _brand(df, "current_team_id", "team")
    return clean(_records(df))


@router.get("/seasons")
def seasons():
    df = query_df("SELECT season_year, count(DISTINCT team_id) teams, count(*) staff FROM staff_resolved GROUP BY 1 ORDER BY 1")
    return clean(_records(df))


@router.get("/team/{team_id}")
def team_staff(team_id: str, season_year: int | None = None):
    """A team's staff for a season, plus staff continuity by season and moves in/out that offseason."""
    from app.coaches_impact import continuity

    yrs = query_df("SELECT DISTINCT season_year FROM staff_resolved WHERE team_id = ? ORDER BY 1", [team_id])["season_year"].tolist()
    if not yrs:
        return clean({"team_id": team_id, "seasons": [], "staff": [], "continuity": [], "moves": []})
    y = season_year or yrs[-1]
    st = query_df("""SELECT s.name, s.title, s.title_norm, s.is_recruiting, s.sort_order, s.email, s.phone, s.image_url,
                            s.bio_url, s.coach_id, s.source, s.url, c.head_coach_years, c.n_schools, c.first_seen
                     FROM staff_resolved s LEFT JOIN coaches c USING (coach_id)
                     WHERE s.team_id = ? AND s.season_year = ? ORDER BY s.sort_order""", [team_id, y])
    # seasons on this staff so far (tenure) per coach
    ten = query_df("""SELECT coach_id, start_year FROM coach_tenures WHERE team_id = ? AND ? BETWEEN start_year AND end_year""",
                   [team_id, y])
    st = st.merge(ten, on="coach_id", how="left")
    st["tenure"] = (y - st["start_year"] + 1).where(st["start_year"].notna())
    mv = query_df("""SELECT m.*, c.name FROM coach_moves m JOIN coaches c USING (coach_id)
                     WHERE m.season_year = ? AND (m.from_team = ? OR m.to_team = ?)""", [y, team_id, team_id])
    mv = _brand(_brand(mv, "from_team", "from"), "to_team", "to")
    t = _tm()
    info = t[t["team_id"] == team_id]
    # schools the current on-court staff coached at before (portal / recruiting connections)
    cids = st[st["title_norm"].isin(["HC", "AHC", "AC", "DPD"])]["coach_id"].dropna().tolist()
    conn = pd.DataFrame()
    if cids:
        conn = query_df(f"""SELECT t.team_id, t.coach_id, c.name, t.start_year, t.end_year, t.title_norm FROM coach_tenures t
                            JOIN coaches c USING (coach_id) WHERE t.coach_id IN ({','.join('?' * len(cids))}) AND t.team_id <> ?""",
                        [*cids, team_id])
        conn = _brand(conn, "team_id", "team")
    return clean({"team_id": team_id, "team": _records(info)[0] if len(info) else None, "season_year": y,
                  "seasons": yrs, "staff": _records(st), "continuity": continuity(team_id), "moves": _records(mv),
                  "connections": _records(conn) if not conn.empty else []})


@router.get("/carousel")
def carousel(season_year: int | None = None, kind: str | None = None, coaching_only: bool = True):
    """Moves for one offseason (season_year = first season in the new role), with team branding + campus
    coordinates for map arcs."""
    if season_year is None:
        season_year = int(query_df("SELECT max(season_year) y FROM coach_moves")["y"].iloc[0])
    sql = """SELECT m.*, c.name, c.head_coach_years, c.image_url FROM coach_moves m JOIN coaches c USING (coach_id)
             WHERE m.season_year = ?"""
    params: list = [season_year]
    if kind:
        sql += " AND m.kind = ?"
        params.append(kind)
    if coaching_only:
        sql += " AND (coalesce(m.to_title, '') IN ('HC','AHC','AC') OR coalesce(m.from_title, '') IN ('HC','AHC','AC'))"
    df = query_df(sql, params)
    df = _brand(_brand(df, "from_team", "from"), "to_team", "to")
    counts = df["kind"].value_counts().to_dict() if not df.empty else {}
    return clean({"season_year": season_year, "counts": counts, "moves": _records(df)})


def _tree(coach_id: str, depth: int = 2, up: int = 1) -> dict:
    e = query_df("SELECT * FROM coach_tree_edges")
    ids = {coach_id}
    edges = []
    # down: assistants (and theirs, as they became head coaches)
    q = deque([(coach_id, 0)])
    while q:
        c, d = q.popleft()
        if d >= depth:
            continue
        sub = e[e["head_id"] == c]
        for r in sub.itertuples():
            edges.append(r._asdict())
            if r.assistant_id not in ids:
                ids.add(r.assistant_id)
                q.append((r.assistant_id, d + 1))
    # up: who this coach served under
    q = deque([(coach_id, 0)])
    while q:
        c, d = q.popleft()
        if d >= up:
            continue
        sub = e[e["assistant_id"] == c]
        for r in sub.itertuples():
            edges.append(r._asdict())
            if r.head_id not in ids:
                ids.add(r.head_id)
                q.append((r.head_id, d + 1))
    nodes = query_df(f"SELECT * FROM coaches WHERE coach_id IN ({','.join('?' * len(ids))})", list(ids))
    nodes = _brand(nodes, "current_team_id", "team")
    ed = pd.DataFrame(edges).drop(columns=["Index"], errors="ignore").drop_duplicates(["head_id", "assistant_id", "team_id"]) \
        if edges else pd.DataFrame()
    if not ed.empty:
        ed = _brand(ed, "team_id", "team")
    return {"root": coach_id, "nodes": _records(nodes), "edges": _records(ed) if not ed.empty else []}


@router.get("/tree/{coach_id}")
def tree(coach_id: str, depth: int = 2, up: int = 1):
    return clean(_tree(coach_id, min(depth, 3), min(up, 2)))


@router.get("/network")
def network(min_hc_years: int = 3, graduated_only: bool = True, max_nodes: int = 400, min_component: int = 3):
    """The D1 coaching-tree network: head coaches + the assistants who went on to be head coaches."""
    e = query_df("SELECT head_id, assistant_id, sum(seasons) seasons, bool_or(graduated) graduated, "
                 "max(last_year) last_year, any_value(team_id) team_id FROM coach_tree_edges GROUP BY 1, 2")
    c = query_df("SELECT * FROM coaches")
    if graduated_only:
        e = e[e["graduated"]]
    heads = set(c[c["head_coach_years"] >= min_hc_years]["coach_id"])
    e = e[e["head_id"].isin(heads) | e["assistant_id"].isin(heads) | e["graduated"]]
    # keep real trees: connected groups of at least `min_component` coaches
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in zip(e["head_id"], e["assistant_id"], strict=True):
        parent[find(a)] = find(b)
    size = pd.Series([find(x) for x in parent]).value_counts()
    keep_ids = {x for x in parent if size[find(x)] >= min_component}
    e = e[e["head_id"].isin(keep_ids)]
    ids = set(e["head_id"]) | set(e["assistant_id"])
    n = c[c["coach_id"].isin(ids)].copy()
    if len(n) > max_nodes:
        deg = pd.concat([e["head_id"], e["assistant_id"]]).value_counts()
        n["deg"] = n["coach_id"].map(deg).fillna(0)
        n = n.sort_values(["deg", "head_coach_years"], ascending=False).head(max_nodes).drop(columns="deg")
        keep = set(n["coach_id"])
        e = e[e["head_id"].isin(keep) & e["assistant_id"].isin(keep)]
    n = _brand(n, "current_team_id", "team")
    return clean({"nodes": _records(n), "edges": _records(e)})


@router.get("/followers")
def followers(season_year: int | None = None):
    """Players who changed schools the same offseason a coach from their staff did (map overlay)."""
    from app.coaches_impact import followers as f

    df = f()
    if df.empty:
        return []
    if season_year:
        df = df[df["season_year"] == season_year]
    names = query_df("SELECT coach_id, name AS coach_name FROM coaches")
    df = df.merge(names, on="coach_id", how="left")
    df = _brand(_brand(df, "from_team", "from"), "to_team", "to")
    cols = ["player_id", "name", "season_year", "coach_id", "coach_name", "title_to", "cis_pct", "from_team", "to_team",
            "from_name", "to_name", "from_lat", "from_lon", "to_lat", "to_lon"]
    return clean(_records(df[[c for c in cols if c in df]]))


@router.get("/impact")
def impact_leaderboard(limit: int = 50):
    from app.coaches_impact import leaderboard

    df = leaderboard(limit)
    return clean(_records(_brand(df, "current_team_id", "team")))


@router.get("/{coach_id}")
def coach(coach_id: str):
    """Career (stints), every staff row, moves, tree (one level each way) and impact."""
    from app.coaches_impact import coach_impact

    c = query_df("SELECT * FROM coaches WHERE coach_id = ?", [coach_id])
    if c.empty:
        raise HTTPException(404, "coach not found")
    c = _brand(c, "current_team_id", "team")
    ten = _brand(query_df("SELECT * FROM coach_tenures WHERE coach_id = ? ORDER BY start_year", [coach_id]), "team_id", "team")
    rows = _brand(query_df("""SELECT team_id, season_year, title, title_norm, is_recruiting, image_url, url
                              FROM staff_resolved WHERE coach_id = ? ORDER BY season_year""", [coach_id]), "team_id", "team")
    mv = query_df("SELECT * FROM coach_moves WHERE coach_id = ? ORDER BY season_year", [coach_id])
    mv = _brand(_brand(mv, "from_team", "from"), "to_team", "to")
    # head coaches they served under and assistants they had (with names)
    under = query_df("""SELECT e.*, c.name, c.head_coach_years, c.current_title_norm FROM coach_tree_edges e
                        JOIN coaches c ON c.coach_id = e.head_id WHERE e.assistant_id = ? ORDER BY e.first_year""", [coach_id])
    staff = query_df("""SELECT e.*, c.name, c.head_coach_years, c.current_title_norm, c.current_team_id FROM coach_tree_edges e
                        JOIN coaches c ON c.coach_id = e.assistant_id WHERE e.head_id = ? ORDER BY e.graduated DESC, e.seasons DESC""",
                     [coach_id])
    players = query_df("""SELECT r.person_id AS player_id, r.name, r.team_id, r.season_year, r.class_code, r.position
                          FROM official_rosters r JOIN staff_resolved s USING (team_id, season_year)
                          WHERE s.coach_id = ? AND r.person_id IS NOT NULL ORDER BY r.season_year DESC""", [coach_id])
    return clean({"coach": _records(c)[0], "tenures": _records(ten), "seasons": _records(rows), "moves": _records(mv),
                  "served_under": _records(_brand(under, "team_id", "team")),
                  "assistants": _records(_brand(staff, "team_id", "team")),
                  "players": _records(players.drop_duplicates(["player_id"]).head(200)),
                  "impact": coach_impact(coach_id)})
