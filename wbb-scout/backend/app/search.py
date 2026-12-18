"""One name search over everyone the database knows: D1 players, FIBA players and unlinked recruits.

Every hit carries the page it opens, so a player without D1 seasons is still reachable."""

from __future__ import annotations

import pandas as pd

from app.intl_model import fold


def _folded(names: pd.Series) -> pd.Series:
    return (names.fillna("").str.normalize("NFKD").str.encode("ascii", "ignore").str.decode("ascii")
            .str.lower().str.split().str.join(" "))


def name_match(names: pd.Series, q: str) -> pd.Series:
    f = _folded(names)
    hit = pd.Series(True, index=names.index)
    for w in fold(q).split():
        hit &= f.str.contains(w, regex=False)
    return hit


def d1_players(q: str, limit: int = 10) -> list[dict]:
    from app.analytics import views

    s = views().seasons
    if s.empty or not fold(q):
        return []
    hit = s[name_match(s["name"], q)].sort_values("season_year")
    if hit.empty:
        return []
    g = hit.groupby("player_id")
    rows = pd.DataFrame({"name": g["name"].last(), "team": g["team_name"].last(), "first": g["season_year"].min(),
                         "last": g["season_year"].max(), "best": g["cis_pct"].max()}).reset_index()
    rows["exact"] = _folded(rows["name"]) == fold(q)
    rows = rows.sort_values(["exact", "last", "best"], ascending=False).head(limit)
    return [{"kind": "d1", "id": r.player_id, "name": r.name, "href": f"/players/{r.player_id}",
             "detail": f"{r.team} · {r.first}–{r.last}" if r.first != r.last else f"{r.team} · {r.last}"}
            for r in rows.itertuples()]


def intl_players(q: str, limit: int = 10, skip_ids: set[str] | None = None) -> list[dict]:
    """FIBA players, minus the ones already listed with their D1 page (`skip_ids`)."""
    from app.intl_model import search

    try:
        df = search(q, limit + len(skip_ids or ()))
    except Exception:  # noqa: BLE001 - the international tables are optional
        return []
    out = []
    for r in df.itertuples():
        if r.d1_player_id and r.d1_player_id in (skip_ids or ()):
            continue
        bits = [r.country, f"{r.best_comp} {r.last_fiba_year}".replace("FIBA ", ""),
                {"Prospect": "prospect", "Senior": "senior national team"}.get(r.status)
                or (f"D1: {r.d1_first_team}" if isinstance(r.d1_first_team, str) and r.d1_first_team else None)]
        out.append({"kind": "intl", "id": r.career_id, "name": r.name, "href": f"/players/{r.career_id}",
                    "detail": " · ".join(b for b in bits if isinstance(b, str) and b)})
    return out[:limit]


def pathway_players(q: str, limit: int = 10, skip_ids: set[str] | None = None) -> list[dict]:
    """Grassroots / high-school / WNBA players with no D1 seasons here and no international row above."""
    from app.pathways import LEVEL_LABEL, search, top_level

    try:
        df = search(q, limit + len(skip_ids or ()), no_d1_only=True)
    except Exception:  # noqa: BLE001 - the pathways tables are optional
        return []
    out = []
    for r in df.itertuples():
        if r.person_id in (skip_ids or ()):
            continue
        level = LEVEL_LABEL.get(top_level(r.levels), "")
        cls = r.recruit_class_year if pd.notna(r.recruit_class_year) else r.est_class_year
        bits = [r.last_team, f"{r.last_league} {r.last_year}",
                f"class of {int(cls)}" if pd.notna(cls) and top_level(r.levels) in ("grassroots", "high_school") else None,
                f"ESPN #{int(r.recruit_rank)}" if pd.notna(r.recruit_rank) else None]
        out.append({"kind": "path", "id": r.person_id, "name": r.name, "href": f"/players/{r.person_id}", "level": level,
                    "detail": " · ".join(b for b in bits if isinstance(b, str) and b)})
    return out[:limit]


def recruits(q: str, limit: int = 10, skip_names: set[str] | None = None) -> list[dict]:
    """Ranked recruits with no college data yet: they live on the Recruit Board, not on a player page."""
    from urllib.parse import quote

    from app.analytics import views

    r = views().recruits
    if r.empty or not fold(q) or "synergy_player_id" not in r:
        return []
    r = r[r["synergy_player_id"].isna()]
    hit = r[name_match(r["name"], q)].sort_values("class_year", ascending=False).head(limit)
    out = []
    for x in hit.to_dict("records"):
        if fold(x["name"]) in (skip_names or ()):  # already listed with her own page
            continue
        rank = f"#{int(x['rank'])}" if pd.notna(x.get("rank")) else "unranked"
        school = x.get("committed_school")
        out.append({"kind": "recruit", "id": f"{x.get('class_year')}:{x['name']}", "name": x["name"],
                    "href": f"/recruits?q={quote(str(x['name']))}",
                    "detail": f"Class of {int(x['class_year'])} · {rank}" + (f" · {school}" if isinstance(school, str) and school else "")})
    return out


def search_people(q: str, limit: int = 8) -> list[dict]:
    d1 = d1_players(q, limit)
    intl = intl_players(q, limit, {r["id"] for r in d1})
    path = pathway_players(q, limit, {r["id"] for r in d1 + intl})
    return d1 + intl + path + recruits(q, max(3, limit // 2), {fold(r["name"]) for r in path})
