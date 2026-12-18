"""Staff ratings: the home program's coaches rate the players they have coached, wherever that was.

An assistant who came from another school has seen those players every day; that is knowledge no box score
has. Each coach on the current staff gets a ballot of every player-season on a team she was on staff for
(`staff_resolved`), rates on-court output 1-5 with the survey rubric, and the ratings are compared with the
model. The ballot shows box-score context only: model scores would anchor the rater.

Ratings from several coaches for the same player-season (the Michigan seasons they shared) are combined the
same way the CSV survey does it: z-scored within rater so a harsh grader counts the same as a generous one.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.db import connect, query_df
from app.survey import MICHIGAN, RUBRIC, _sp, consensus

# What a coach scores for each player-season, all 1-5, and the model number each is compared with.
SCORES = {"rating": "cis_pct", "offense": "off_impact", "defense": "def_impact", "talent": "tnt_pct"}
FIELDS = (*SCORES, "confidence", "notes")
MIN_POSS = 100   # a season this small is not worth a coach's time to rate
RATER_MIN = 8    # ratings before a coach's own agreement number means anything


def home_team() -> dict:
    """The program this install is built around."""
    from app.config import get_settings

    tid = getattr(get_settings(), "wbb_home_team_id", "") or MICHIGAN
    t = query_df("SELECT team_id, full_name, name, conference FROM syn_teams WHERE team_id = ?", [tid])
    row = t.iloc[0].to_dict() if not t.empty else {"team_id": tid, "full_name": "Home team", "name": "Home", "conference": None}
    return {"team_id": tid, "name": row["full_name"] or row["name"], "short_name": row["name"], "conference": row["conference"]}


def _seasons() -> pd.DataFrame:
    from app.analytics import views

    return views().seasons


def _stints(coach_ids: list[str]) -> pd.DataFrame:
    if not coach_ids:
        return pd.DataFrame(columns=["coach_id", "team_id", "season_year", "title_norm"])
    marks = ",".join("?" * len(coach_ids))
    return query_df(f"""SELECT DISTINCT coach_id, team_id, season_year, title_norm FROM staff_resolved
                        WHERE coach_id IN ({marks})""", coach_ids)


def _ratings(coach_ids: list[str] | None = None, scored_only: bool = True) -> pd.DataFrame:
    """Saved rows. `scored_only` keeps the ones with at least one 1-5 score (a row can hold only "how well I know her")."""
    df = query_df("SELECT * FROM staff_ratings")
    for c in FIELDS:  # a database from an older version gains the newer columns on its next write, not on a read
        if c not in df:
            df[c] = np.nan
    if scored_only:
        df = df[df[list(SCORES)].notna().any(axis=1)]
    return df if coach_ids is None else df[df["coach_id"].isin(coach_ids)]


def staff(team_id: str | None = None) -> list[dict]:
    """The current staff, each with how many player-seasons she can rate and how many she has rated."""
    team_id = team_id or home_team()["team_id"]
    st = query_df("""SELECT coach_id, name, title, title_norm, image_url, sort_order FROM staff_resolved
                     WHERE team_id = ? AND season_year = (SELECT max(season_year) FROM staff_resolved WHERE team_id = ?)
                     ORDER BY sort_order""", [team_id, team_id])
    if st.empty:
        return []
    ids = st["coach_id"].tolist()
    stints, s, done = _stints(ids), _seasons(), _ratings(ids)
    elig = s[s["possessions"].fillna(0) >= MIN_POSS][["team_id", "season_year", "player_id"]]
    j = stints.merge(elig, on=["team_id", "season_year"])
    n = j.groupby("coach_id").size()
    schools = stints.groupby("coach_id")["team_id"].nunique()
    rated = done[done["rating"].notna()].groupby("coach_id").size()
    return [{**r, "ballot": int(n.get(r["coach_id"], 0)), "rated": int(rated.get(r["coach_id"], 0)),
             "schools": int(schools.get(r["coach_id"], 0))} for r in st.drop(columns="sort_order").to_dict("records")]


def ballot(coach_id: str) -> dict:
    """Every player-season this coach was on staff for, newest first, with her rating where she has given one."""
    stints = _stints([coach_id])
    s = _seasons()
    s = s[s["possessions"].fillna(0) >= MIN_POSS]
    j = stints.merge(s, on=["team_id", "season_year"])
    name = query_df("SELECT name FROM coaches WHERE coach_id = ?", [coach_id])
    if j.empty:
        return {"coach_id": coach_id, "name": name["name"].iloc[0] if not name.empty else coach_id, "rubric": RUBRIC[:6], "items": []}
    g = j["games"].where(j["games"] > 0)
    out = pd.DataFrame({
        "player_id": j["player_id"], "name": j["name"], "season_year": j["season_year"], "team_id": j["team_id"],
        "team_name": j["team_name"], "her_title": j["title_norm"], "games": j["games"],
        "mpg": (j["minutes"] / g).round(1), "ppg": (j["points"] / g).round(1),
        "rpg": ((j["off_reb"].fillna(0) + j["def_reb"].fillna(0)) / g).round(1), "apg": (j["assists"] / g).round(1),
    })
    mine = _ratings([coach_id], scored_only=False)[["player_id", "season_year", "team_id", *FIELDS]]
    out = out.merge(mine, on=["player_id", "season_year", "team_id"], how="left")
    out = out.sort_values(["season_year", "mpg"], ascending=[False, False])
    return {"coach_id": coach_id, "name": name["name"].iloc[0] if not name.empty else coach_id, "rubric": RUBRIC[:6],
            "items": out.to_dict("records")}


def rate(coach_id: str, player_id: str, season_year: int, team_id: str, **changes) -> dict:
    """Save one coach's answers for one player-season. Only the fields passed change; None clears a field, and a row
    with nothing left in it is removed. Only a player-season on that coach's own ballot is accepted."""
    unknown = set(changes) - set(FIELDS)
    if unknown:
        raise ValueError(f"unknown field: {', '.join(sorted(unknown))}")
    for k in SCORES:
        if changes.get(k) is not None and not 1 <= changes[k] <= 5:
            raise ValueError(f"{k} must be between 1 and 5")
    if changes.get("confidence") is not None and not 1 <= changes["confidence"] <= 3:
        raise ValueError("confidence must be between 1 and 3")
    on_staff = query_df("SELECT 1 FROM staff_resolved WHERE coach_id = ? AND team_id = ? AND season_year = ? LIMIT 1",
                        [coach_id, team_id, season_year])
    s = _seasons()
    played = ((s["player_id"] == player_id) & (s["team_id"] == team_id) & (s["season_year"] == season_year)).any()
    if on_staff.empty or not played:
        raise ValueError("that player-season is not on this coach's ballot")
    key = [coach_id, player_id, season_year, team_id]
    where = "coach_id = ? AND player_id = ? AND season_year = ? AND team_id = ?"
    with connect() as con:
        old = con.execute(f"SELECT {', '.join(FIELDS)} FROM staff_ratings WHERE {where}", key).fetchone()
        row = {**dict(zip(FIELDS, old or [None] * len(FIELDS))), **changes}
        if isinstance(row["notes"], str):
            row["notes"] = row["notes"].strip()[:500] or None
        con.execute(f"DELETE FROM staff_ratings WHERE {where}", key)
        kept = any(row[k] is not None for k in FIELDS)
        if kept:
            con.execute(f"""INSERT INTO staff_ratings (coach_id, player_id, season_year, team_id, {', '.join(FIELDS)}, updated_at)
                            VALUES (?, ?, ?, ?, {', '.join('?' * len(FIELDS))}, now())""", key + [row[k] for k in FIELDS])
    return {"saved": kept, **row}


def results(team_id: str | None = None) -> dict:
    """How the staff's ratings line up with the model, overall and per coach, and where they disagree most."""
    st = staff(team_id)
    names = {c["coach_id"]: c["name"] for c in st}
    every = _ratings(list(names))
    r = every[every["rating"].notna()]
    s = _seasons()
    s = s[["player_id", "season_year", "team_id", "name", "team_name", *[c for c in dict.fromkeys(SCORES.values()) if c in s]]]
    # each extra question against the model number it should track (average across coaches per player-season)
    by_score = {}
    for field, col in SCORES.items():
        d = every.dropna(subset=[field]).groupby(["player_id", "season_year", "team_id"])[field].mean().reset_index()
        d = d.merge(s, on=["player_id", "season_year", "team_id"], how="left")
        by_score[field] = {"n": len(d), "vs_model": _sp(d[field], d[col]) if col in d and len(d) else None, "model": col}
    if r.empty:
        return {"n_ratings": 0, "n_items": 0, "raters": [], "disagreements": [], "by_score": by_score}
    r = r.assign(item_id=r["player_id"] + ":" + r["season_year"].astype(str) + ":" + r["team_id"], rater=r["coach_id"])
    cons = consensus(r).merge(r.drop_duplicates("item_id")[["item_id", "player_id", "season_year", "team_id"]], on="item_id")
    cons = cons.merge(s, on=["player_id", "season_year", "team_id"], how="left")
    rr = r.merge(s, on=["player_id", "season_year", "team_id"], how="left")
    raters = []
    for cid, d in rr.groupby("coach_id"):
        enough = len(d) >= RATER_MIN
        raters.append({"coach_id": cid, "name": names.get(cid, cid), "n": len(d), "mean": round(float(d["rating"].mean()), 2),
                       "schools": int(d["team_id"].nunique()),
                       "vs_output": _sp(d["rating"], d["cis_pct"]) if enough else None,
                       "vs_talent": _sp(d["rating"], d["tnt_pct"]) if enough else None})
    # the model on the same 1-5 footing: its percentile cut into fifths
    cons["model_band"] = (cons["cis_pct"] / 20).clip(0, 4.999).add(1)
    cons["gap"] = cons["consensus"] - cons["model_band"]
    far = cons.dropna(subset=["gap"]).reindex(cons["gap"].abs().sort_values(ascending=False).index).head(12)
    shared = cons[cons["n_raters"] >= 2]
    return {
        "n_ratings": len(r), "n_items": len(cons), "n_shared": len(shared),
        "vs_output": _sp(cons["consensus"], cons["cis_pct"]), "vs_talent": _sp(cons["consensus"], cons["tnt_pct"]),
        "shared_spread": round(float(shared["sd"].mean()), 2) if len(shared) else None,
        "raters": sorted(raters, key=lambda x: -x["n"]), "by_score": by_score,
        "disagreements": [{"player_id": x.player_id, "name": x.name, "team_name": x.team_name, "season_year": int(x.season_year),
                           "staff": round(float(x.consensus), 1), "model_pct": None if pd.isna(x.cis_pct) else round(float(x.cis_pct)),
                           "gap": round(float(x.gap), 1), "n_raters": int(x.n_raters)} for x in far.itertuples()],
    }
