from __future__ import annotations

import math

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.analytics import breakdown, views
from app.capabilities import readiness
from app.config import get_settings
from app.db import query_df

app = FastAPI(title="WBB Scout API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])


def _include_route_modules() -> None:
    """Every app/api/routes/<area>.py that defines `router = APIRouter()` is mounted automatically,
    so parallel workstreams add endpoints without editing this file."""
    import importlib
    import pkgutil

    from app.api import routes

    for m in sorted(pkgutil.iter_modules(routes.__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"app.api.routes.{m.name}")
        if hasattr(mod, "router"):
            app.include_router(mod.router)


def records(df: pd.DataFrame) -> list[dict]:
    """JSON-safe records (NaN -> None)."""
    rows = df.to_dict("records")
    return [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in rows]


@app.post("/api/refresh")
def refresh():
    """Re-read the database now (after an ingest) instead of waiting for the 10-minute refresh."""
    from app.analytics import data_version

    return {"version": data_version(force=True)}


@app.get("/api/status")
def status():
    s = get_settings()
    meta = dict(query_df("SELECT key, value FROM meta").values.tolist())
    counts = {t: int(query_df(f"SELECT count(*) n FROM {t}")["n"][0])
              for t in ["recruits", "transfers", "syn_player_seasons", "syn_play_types", "espn_athlete_seasons"]}
    v = views()
    from app.staff_calibration import home_team
    from app.updater import role, version

    return {"data_source": v.source, "synergy_configured": s.synergy_configured, "meta": meta, "counts": counts,
            "freshness": _freshness(v, meta), "capabilities": readiness(), "home_team": home_team(),
            "role": role(), "version": version()}


def _freshness(v, meta: dict) -> dict:
    """What the loaded data actually covers, so the UI never implies it is current when it is not.

    `updated_at` is the last time the Synergy ingest finished, not proof every record was refreshed then, and
    `synergy_configured` only means credentials are present — nothing here validates the connection.
    """
    from app.config import current_season

    cur = current_season()
    through = int(v.seasons["season_year"].max()) if v.source == "live" and not v.seasons.empty else None
    return {
        "current_season": cur,
        "through_season": through,
        "covers_current_season": through is not None and through >= cur,
        "updated_at": (meta.get("synergy_last_ingest") or meta.get("espn_seasons_last_ingest")) if v.source == "live" else None,
    }


def _team_season(season_year: int | None) -> int:
    """The requested season, or the latest loaded one; a readable 404 instead of an IndexError on an empty install."""
    if season_year:
        return season_year
    from app.teams import team_seasons_available

    years = team_seasons_available()
    if not years:
        raise HTTPException(404, "No team seasons are loaded yet. Load the demo data or run setup first.")
    return years[-1]


@app.get("/api/overview")
def overview():
    v = views()
    r = v.recruits
    if r.empty:
        return {"source": v.source, "kpis": {}, "scatter": [], "steals": [], "busts": []}
    linked = r.dropna(subset=["synergy_player_id"])
    mature_cutoff = v.seasons["season_year"].max() - 3
    mature = r[(r["class_year"] <= mature_cutoff) & r["synergy_player_id"].notna()]
    corr = linked[["rank", "outcome_pct"]].corr(method="spearman").iloc[0, 1] if len(linked) > 5 else None
    cols = ["synergy_player_id", "name", "class_year", "rank", "position", "height_in", "state", "college_role",
            "outcome_pct", "expected_pct", "value_over_rank", "tier", "committed_school"]
    return {
        "source": v.source,
        "kpis": {
            "recruits": len(r), "linked": len(linked),
            "classes": sorted(int(c) for c in r["class_year"].unique()),
            "rank_outcome_spearman": None if corr is None else round(float(-corr), 3),
            "top25_star_rate": round(float((linked[linked["rank"] <= 25]["tier"] == "Star").mean() * 100), 1),
            "outside50_starter_rate": round(float((linked[linked["rank"] > 50]["tier"].isin(["Star", "Starter"])).mean() * 100), 1),
            "transfers_tracked": len(v.transfers),
        },
        "scatter": records(r[cols]),
        # steals/busts only from classes with >= 3 college seasons observed — younger outcomes are noise
        "steals": records(mature.nlargest(8, "value_over_rank")[cols]),
        "busts": records(mature.nsmallest(8, "value_over_rank")[cols]),
        "mature_through_class": int(mature_cutoff),
        "by_role": breakdown(r, "college_role"),
        "by_region": breakdown(r, "region"),
        "by_division": breakdown(r, "division"),
        "by_hub": breakdown(r, "hub_flag"),
        "by_circuit": breakdown(r, "aau_circuit"),
        "by_position": breakdown(r, "position"),
    }


@app.get("/api/recruits")
def recruits(class_year: int | None = None, role: str | None = None, region: str | None = None,
             q: str | None = Query(None, max_length=100), sort: str = "rank",
             limit: int = Query(500, ge=1, le=2000)):
    r = views().recruits
    if r.empty:
        return []
    if sort.startswith("_") or sort not in r.columns:
        raise HTTPException(400, f"Cannot sort recruits by '{sort}'.")
    if class_year:
        r = r[r["class_year"] == class_year]
    if role:
        r = r[r["college_role"] == role]
    if region:
        r = r[r["region"] == region]
    if q:
        r = r[r["name"].str.contains(q, case=False, na=False, regex=False)
              | r["committed_school"].str.contains(q, case=False, na=False, regex=False)]
    asc = sort in ("rank", "name", "class_year")
    r = r.sort_values(sort, ascending=asc, na_position="last").head(limit).drop(columns=["_order"], errors="ignore")
    return records(_with_circuit(r))


@app.get("/api/prospects")
def prospects(class_year: int | None = None, q: str | None = Query(None, max_length=100), uncommitted: bool = False,
              limit: int = Query(400, ge=1, le=2000)):
    """The current recruiting board: classes that have not reached college yet (ESPN-ranked plus Synergy circuit players)."""
    from app.api.util import clean
    from app.pathways import prospect_classes
    from app.pathways import prospects as f

    classes = prospect_classes()
    if not classes:
        return {"classes": [], "class_year": None, "rows": []}
    year = class_year if class_year in classes else classes[0]
    return clean({"classes": classes, "class_year": year, "rows": records(f(year, q, uncommitted, limit))})


def _with_circuit(r: pd.DataFrame) -> pd.DataFrame:
    """Each recruit's latest grassroots summer from Synergy, and the page to open for her: her D1 page when she has
    college seasons, her prospect page when Synergy only has her circuit or high-school lines."""
    r = r.copy()
    if "synergy_player_id" not in r or "class_year" not in r:
        return r
    r["page_id"] = r["synergy_player_id"]
    try:
        from app.pathways import recruit_circuit

        c = recruit_circuit()
    except Exception:  # noqa: BLE001 - the pathways tables are optional
        return r
    if c.empty:
        return r
    cols = [x for x in c.columns if x.startswith("circuit_")]
    by_d1 = c.dropna(subset=["d1_player_id"]).drop_duplicates("d1_player_id").set_index("d1_player_id")
    by_name = c.dropna(subset=["recruit_name"]).drop_duplicates(["recruit_name", "recruit_class_year"]).set_index(["recruit_name", "recruit_class_year"])
    keys = list(zip(r["name"], r["class_year"]))
    for col in cols:
        linked = r["synergy_player_id"].map(by_d1[col]) if len(by_d1) else pd.Series(index=r.index, dtype=object)
        named = pd.Series([by_name[col].get(k) for k in keys], index=r.index) if len(by_name) else pd.Series(index=r.index, dtype=object)
        r[col] = linked.where(linked.notna(), named)
    if len(by_name):
        prospect = pd.Series([by_name["person_id"].get(k) for k in keys], index=r.index)
        r["page_id"] = r["page_id"].where(r["page_id"].notna(), prospect)
    return r


@app.get("/api/transfers")
def transfers(cycle_year: int | None = None, move: str | None = None, role: str | None = None):
    t = views().transfers
    if t.empty:
        return {"rows": [], "by_role": [], "by_usage": []}
    if cycle_year:
        t = t[t["cycle_year"] == cycle_year]
    if move:
        t = t[t["move"] == move]
    if role:
        t = t[t["role"] == role]
    done = t[t["outcome"] != "Pending"].copy()
    by_usage = []
    if not done.empty:
        done["usage_band"] = pd.cut(done["pre_usage"], [0, .2, .24, .28, 1], labels=["<20%", "20-24%", "24-28%", "28%+"])
        by_usage = (done.groupby(["usage_band", "move"], observed=True)["delta_ppp"].agg(["mean", "count"])
                        .reset_index().round(3).astype({"usage_band": str}).to_dict("records"))
    return {
        "rows": records(t.sort_values("delta_cis_pct", ascending=False, na_position="last")),
        "by_role": breakdown(done[done["move"] == "Step up"] if not done.empty else done, "role", "delta_cis_pct"),
        "by_usage": by_usage,
    }


@app.get("/api/players/{player_id}")
def player(player_id: str):
    v = views()
    s = v.seasons[v.seasons["player_id"] == player_id].sort_values("season_year")
    if s.empty:
        raise HTTPException(404, "player not found")
    rec = v.recruits[v.recruits["synergy_player_id"] == player_id] if not v.recruits.empty else pd.DataFrame()
    pt = v.play_types[v.play_types["player_id"] == player_id]
    last_season = s["season_id"].iloc[-1]
    tr = v.transfers[v.transfers["player_id"] == player_id] if not v.transfers.empty else pd.DataFrame()
    return {
        "name": s["name"].iloc[-1],
        "recruit": records(rec)[0] if not rec.empty else None,
        "seasons": records(_with_michigan_projection(s, v)[[c for c in (
            "season_year", "team_name", "conference", "games", "minutes", "ppp", "usage_proxy", "impact", "wins_added",
            "cis_pct", "offensive_role", "points", "possessions", "tnt", "tnt_pct", "team_effect", "tnt_reliability",
            "net_c", "michigan_impact") if c in s or c == "michigan_impact"]]),
        "talent_beta": (v.talent or {}).get("beta"),
        "play_types": records(pt[pt["season_id"] == last_season].sort_values("time_pct", ascending=False)),
        "transfers": records(tr),
    }


def _with_michigan_projection(s: pd.DataFrame, v) -> pd.DataFrame:
    """Expected Synergy impact for each season's team-neutral talent on Michigan's latest team."""
    from app.features.talent import project_to_team
    from app.survey import MICHIGAN

    s = s.copy()
    m = v.seasons[v.seasons["team_id"] == MICHIGAN]
    if m.empty or "tnt" not in s:
        s["michigan_impact"] = None
        return s
    net = float(m.sort_values("season_year")["net_c"].iloc[-1])
    s["michigan_impact"] = [project_to_team(t, net, v.talent or {}) for t in s["tnt"]]
    return s


@app.get("/api/filters")
def filters():
    v = views()
    r = v.recruits
    return {
        "class_years": sorted(int(x) for x in r["class_year"].unique()) if not r.empty else [],
        "roles": sorted(x for x in r.get("college_role", pd.Series(dtype=str)).dropna().unique()) if not r.empty else [],
        "regions": sorted(x for x in r.get("region", pd.Series(dtype=str)).dropna().unique()) if not r.empty else [],
        "cycle_years": sorted(int(x) for x in v.transfers["cycle_year"].unique()) if not v.transfers.empty else [],
    }


# ---- Teams ---------------------------------------------------------------

def _clean(o):
    """Recursively make numpy/NaN values JSON-safe."""
    import numpy as np
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if math.isnan(float(o)) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if o is pd.NaT:
        return None
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


@app.get("/api/teams")
def teams_list(season_year: int | None = None):
    from app.teams import list_teams, team_seasons_available

    years = team_seasons_available()
    if not years:
        return {"seasons": [], "season_year": None, "teams": []}
    y = season_year or years[-1]
    return _clean({"seasons": years, "season_year": y, "teams": list_teams(y)})


@app.get("/api/teams/{team_id}")
def team(team_id: str, season_year: int | None = None):
    from app.teams import team_detail

    y = _team_season(season_year)
    try:
        return _clean(team_detail(team_id, y))
    except KeyError:
        raise HTTPException(404, "team-season not found")


@app.get("/api/teams/{team_id}/fits")
def team_fits(team_id: str, season_year: int | None = None, limit: int = Query(25, ge=1, le=500),
              available_only: bool = False):
    from app.teams import portal_fits

    y = _team_season(season_year)
    try:
        return _clean(portal_fits(team_id, y, limit, available_only))
    except KeyError:
        raise HTTPException(404, "team-season not found")


# ---- Deep analytics (events / court) ---------------------------------------

@app.get("/api/players/{player_id}/deep")
def player_deep_ep(player_id: str, season_year: int | None = None):
    from app.deep import player_deep

    return _clean(player_deep(player_id, season_year))


@app.get("/api/players/{player_id}/comps")
def player_comps_ep(player_id: str, season_year: int):
    from app.deep import statistical_comps, synergy_comps

    return _clean({"historical": statistical_comps(player_id, season_year, historical=True),
                   "current": statistical_comps(player_id, season_year, k=8, historical=False),
                   "synergy": synergy_comps(player_id, season_year)})


@app.get("/api/teams/{team_id}/deep")
def team_deep_ep(team_id: str, season_year: int | None = None):
    from app.deep import team_deep

    return _clean(team_deep(team_id, _team_season(season_year)))


# ---- Pipelines & geography -------------------------------------------------

@app.get("/api/geo")
def geo(level: str = "state", since: int | None = None):
    from app.pipelines import geo_summary

    return _clean(geo_summary(level, since))


@app.get("/api/geo/{level}/{area}")
def geo_area(level: str, area: str):
    from app.pipelines import area_detail

    return _clean(area_detail(level, area))


@app.get("/api/teams/{team_id}/pipeline")
def team_pipeline_ep(team_id: str):
    from app.pipelines import team_pipeline

    return _clean(team_pipeline(team_id))


@app.get("/api/aau")
def aau(circuit: str | None = None):
    from app.pipelines import aau_programs

    return _clean(aau_programs(circuit))


# ---- Calibration -------------------------------------------------------------

from pydantic import BaseModel


class LabelIn(BaseModel):
    player_id: str
    name: str
    label: str | None = None
    note: str = ""


@app.get("/api/calibration")
def calibration_get():
    from app.calibration import evaluate, suggestions
    from app.features.success import DEFAULTS

    return _clean({"defaults": DEFAULTS, "evaluation": evaluate(), "suggestions": suggestions()})


@app.post("/api/calibration/preview")
def calibration_preview(settings: dict):
    from app.calibration import evaluate

    return _clean(evaluate(settings))


@app.post("/api/calibration/label")
def calibration_label(body: LabelIn):
    from app.calibration import set_label

    set_label(body.player_id, body.name, body.label, body.note)
    return {"ok": True}


@app.post("/api/calibration/fit")
def calibration_fit():
    from app.calibration import fit

    return _clean(fit())


@app.post("/api/calibration/apply")
def calibration_apply(settings: dict):
    from app.calibration import apply

    return _clean(apply(settings))


@app.post("/api/calibration/reset")
def calibration_reset():
    from app.calibration import reset

    return _clean(reset())


@app.get("/api/calibration/search")
def calibration_search(q: str):
    from app.calibration import search_players

    return _clean(search_players(q))


_include_route_modules()


def _mount_web_app() -> None:
    """Serve the built web app (frontend/dist) from this server, so a release needs no Node and no second process.

    Only when a build exists: in development Vite serves the UI on :5173 and proxies /api here. Registered last, so
    every /api route above wins; unknown paths fall back to index.html for the client-side router.
    """
    import os
    from pathlib import Path

    from fastapi.responses import FileResponse

    dist = Path(os.environ.get("WBB_UI_DIR") or Path(__file__).resolve().parents[3] / "frontend" / "dist").resolve()
    if not (dist / "index.html").is_file():
        return

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        f = (dist / path).resolve()
        if path and f.is_file() and f.is_relative_to(dist):  # never serve files outside the build
            return FileResponse(f)
        if path.startswith("assets/"):  # a missing bundle file is a real 404, not the app shell
            raise HTTPException(404, "Not Found")
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


_mount_web_app()


@app.on_event("startup")
def _auto_updates() -> None:
    """Weekly check for new data while the app is open (not under the test suite, and not when switched off)."""
    import os
    import sys

    if "pytest" in sys.modules or os.environ.get("WBB_NO_AUTO_UPDATE"):
        return
    from app.updater import start_auto_updates

    start_auto_updates()
