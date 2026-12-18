"""Staff calibration survey: several raters score ~50 player-seasons 1-5 on output.

Workflow (CLI `wbb survey ...` or the Calibration page):
  1. build    Sample Michigan player-seasons 2019-20 onward, stratified by season and by the
              model's own talent quintile (so the sample spans reserves to stars), plus a few
              "cross-team" seasons: the same players at their other schools (transfers in/out).
              Those let the survey check the team adjustment, which a one-team sample can't.
  2. export   One CSV per rater. Box-score context only, no model scores (they'd anchor the
              rater), rows shuffled per rater.
  3. import   Read the returned CSVs; validate ids and 1-5 ratings; blanks are allowed.
  4. analyse  Consensus per item (each rater z-scored so a harsh grader counts the same as a
              generous one, weighted by confidence), rater agreement (ICC, Krippendorff's alpha,
              leave-one-rater-out), and agreement of CIS / TNT with the consensus.
  5. fit      Grid-search the CIS weights (including the TNT term) and tier cut-offs against the
              consensus, with 5-fold cross-validation so ~50 rows can't overfit.
"""

from __future__ import annotations

import csv
import io
import itertools
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from app.db import connect, query_df

MICHIGAN = "54457ddd300969b132fd05f0"
RUBRIC = [
    "Rate each player's ON-COURT OUTPUT for that season only (not potential, not later seasons).",
    "1 = little impact / end of bench",
    "2 = situational rotation player",
    "3 = solid rotation contributor",
    "4 = high-level starter",
    "5 = all-conference-level output",
    "confidence_1_to_3: 1 = barely remember her that year, 3 = know that season well (blank = 2).",
    "Leave rating blank if you can't judge a row. Don't add, delete or reorder columns.",
]
COLUMNS = ["survey_id", "item_id", "rater", "player", "season", "team", "class", "position", "height",
           "games", "minutes_pg", "ppg", "rpg", "apg", "rating_1_to_5", "confidence_1_to_3", "notes"]
# survey rating -> model tier (tiers.py thresholds are fit against this mapping)
BAND = {1: "Reserve", 2: "Reserve", 3: "Rotation", 4: "Starter", 5: "Star"}


def _season_label(y: int) -> str:
    return f"{y - 1}-{str(y)[-2:]}"


def _exists(table: str) -> bool:
    try:
        query_df(f"SELECT 1 FROM {table} LIMIT 1")
        return True
    except Exception:  # noqa: BLE001
        return False


# ---- 1. sample ---------------------------------------------------------------

def build_sample(n: int = 50, cross: int = 10, seed: int = 7, team_id: str = MICHIGAN,
                 min_poss: int = 100, seasons: pd.DataFrame | None = None, note: str = "") -> dict:
    """Draw and persist a survey sample. Returns {survey_id, items}."""
    if seasons is None:
        from app.analytics import views
        seasons = views().seasons
    rng = np.random.default_rng(seed)
    s = seasons[seasons["possessions"].fillna(0) >= min_poss].copy()
    home = s[s["team_id"] == team_id].copy()
    if home.empty:
        raise ValueError(f"No player-seasons with {min_poss}+ possessions for team {team_id}.")
    # stratify: season x talent quintile, proportional allocation (largest remainder)
    home["q"] = pd.qcut(home["tnt_pct"].rank(method="first"), 5, labels=False) if len(home) >= 5 else 0
    strata = home.groupby(["season_year", "q"])
    take = min(n, len(home))
    alloc = strata.size() / len(home) * take
    k = np.floor(alloc).astype(int)
    rem = (alloc - k).sort_values(ascending=False)
    k[rem.index[: take - k.sum()]] += 1
    picks = []
    for key, g in strata:
        m = int(k.get(key, 0))
        if m:
            picks.append(g.iloc[rng.choice(len(g), size=min(m, len(g)), replace=False)])
    sample = pd.concat(picks)
    if len(sample) < take:  # a stratum was smaller than its share: top up at random
        rest = home.drop(sample.index)
        sample = pd.concat([sample, rest.iloc[rng.choice(len(rest), size=take - len(sample), replace=False)]])
    sample = sample.assign(kind="program").sort_values(["season_year", "name"])
    # cross-team: same people (any of the program's players), other schools
    people = set(home["player_id"])
    away = s[s["player_id"].isin(people) & (s["team_id"] != team_id)]
    if cross and not away.empty:
        away = away.iloc[rng.choice(len(away), size=min(cross, len(away)), replace=False)]
        sample = pd.concat([sample, away.assign(kind="cross_team").sort_values(["season_year", "name"])])
    sample = sample.reset_index(drop=True)
    sample["item_id"] = [("M" if kd == "program" else "X") + f"{i + 1:02d}"
                         for kd, i in zip(sample["kind"], sample.groupby("kind").cumcount())]
    survey_id = f"S{datetime.now():%Y%m%d%H%M%S}"
    items = pd.DataFrame({
        "survey_id": survey_id, "item_id": sample["item_id"], "player_id": sample["player_id"],
        "season_year": sample["season_year"].astype(int), "team_id": sample["team_id"], "name": sample["name"],
        "team_name": sample["team_name"], "kind": sample["kind"]})
    with connect() as con:
        con.execute("INSERT INTO survey_runs VALUES (?, ?, ?, ?, ?, now())", [survey_id, team_id, len(items), seed, note])
        con.register("_items", items)
        con.execute("INSERT INTO survey_items SELECT * FROM _items")
        con.unregister("_items")
    return {"survey_id": survey_id, "items": items.to_dict("records")}


def runs() -> list[dict]:
    if not _exists("survey_runs"):
        return []
    r = query_df("""SELECT r.*, (SELECT count(DISTINCT rater) FROM survey_ratings s WHERE s.survey_id = r.survey_id) AS n_raters,
                           (SELECT count(*) FROM survey_ratings s WHERE s.survey_id = r.survey_id AND s.rating IS NOT NULL) AS n_ratings
                    FROM survey_runs r ORDER BY created_at DESC""")
    return r.astype(object).where(r.notna(), None).to_dict("records")


def latest_id() -> str | None:
    r = runs()
    return r[0]["survey_id"] if r else None


def items(survey_id: str) -> pd.DataFrame:
    return query_df("SELECT * FROM survey_items WHERE survey_id = ? ORDER BY item_id", [survey_id])


# ---- 2. export ---------------------------------------------------------------

def _context(it: pd.DataFrame, seasons: pd.DataFrame | None = None) -> pd.DataFrame:
    """Box-score context for each item (no model scores)."""
    if seasons is None:
        from app.analytics import views
        seasons = views().seasons
    s = seasons.set_index(["player_id", "season_year", "team_id"])
    rows = []
    try:
        ros = query_df("SELECT team_id, season_year, person_id, class_code, position, height_in FROM official_rosters")
        ros = ros.dropna(subset=["person_id"]).drop_duplicates(["team_id", "season_year", "person_id"]).set_index(
            ["person_id", "season_year", "team_id"])
    except Exception:  # noqa: BLE001
        ros = pd.DataFrame()
    for r in it.itertuples():
        key = (r.player_id, r.season_year, r.team_id)
        p = s.loc[key] if key in s.index else None
        if isinstance(p, pd.DataFrame):
            p = p.iloc[0]
        ro = ros.loc[key] if not ros.empty and key in ros.index else None
        if isinstance(ro, pd.DataFrame):
            ro = ro.iloc[0]
        g = (p["games"] if p is not None else 0) or 0
        per = (lambda x, g=g: round(float(x) / g, 1) if g and x is not None and pd.notna(x) else "")
        h = (ro["height_in"] if ro is not None and pd.notna(ro["height_in"]) else
             (p.get("height_in") if p is not None else None))
        rows.append({
            "item_id": r.item_id, "player": r.name, "season": _season_label(int(r.season_year)), "team": r.team_name,
            "class": "" if ro is None or pd.isna(ro["class_code"]) else ro["class_code"],
            "position": "" if ro is None or pd.isna(ro["position"]) else ro["position"],
            "height": "" if h is None or pd.isna(h) else f"{int(h) // 12}'{int(h) % 12}\"",
            "games": int(g) if g else "",
            "minutes_pg": per(p["minutes"]) if p is not None else "",
            "ppg": per(p["points"]) if p is not None else "",
            "rpg": per((p["off_reb"] or 0) + (p["def_reb"] or 0)) if p is not None else "",
            "apg": per(p["assists"]) if p is not None else "",
        })
    return pd.DataFrame(rows)


def export_csv(survey_id: str, rater: str, seasons: pd.DataFrame | None = None, seed: int | None = None) -> str:
    """CSV text for one rater: rubric lines (#), header, shuffled rows."""
    it = items(survey_id)
    ctx = _context(it, seasons)
    import hashlib
    h = int(hashlib.sha1(f"{survey_id}|{rater}".encode()).hexdigest()[:8], 16)
    rs = np.random.default_rng(seed if seed is not None else h)
    ctx = ctx.iloc[rs.permutation(len(ctx))]
    buf = io.StringIO()
    for line in RUBRIC:
        buf.write(f"# {line}\n")
    w = csv.DictWriter(buf, fieldnames=COLUMNS)
    w.writeheader()
    for row in ctx.to_dict("records"):
        w.writerow({**row, "survey_id": survey_id, "rater": rater, "rating_1_to_5": "", "confidence_1_to_3": "", "notes": ""})
    return buf.getvalue()


def export_files(survey_id: str, raters: list[str], out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir) / survey_id
    out_dir.mkdir(parents=True, exist_ok=True)
    from app.analytics import views
    seasons = views().seasons
    paths = []
    for r in raters:
        p = out_dir / f"{_slug(r)}.csv"
        p.write_text(export_csv(survey_id, r, seasons))
        paths.append(p)
    (out_dir / "README.txt").write_text("\n".join(RUBRIC) + "\n\nReturn your filled-in CSV unchanged apart from the last three columns.\n")
    return paths


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_") or "rater"


# ---- 3. import ---------------------------------------------------------------

def parse_csv(text: str, default_rater: str | None = None, survey_id: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Parse one returned CSV. Returns (ratings frame, error messages). Rubric lines (#) are skipped."""
    lines = [ln for ln in text.lstrip("﻿").splitlines() if not ln.lstrip().startswith("#")]
    if not lines:
        return pd.DataFrame(), ["File is empty."]
    df = pd.read_csv(io.StringIO("\n".join(lines)), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    missing = {"item_id", "rating_1_to_5"} - set(df.columns)
    if missing:
        return pd.DataFrame(), [f"Missing column(s): {', '.join(sorted(missing))}."]
    errors, rows = [], []
    for i, r in df.iterrows():
        line = i + 2  # header is line 1 (after rubric)
        sid = (r.get("survey_id") or survey_id or "").strip()
        rater = (r.get("rater") or default_rater or "").strip()
        item = str(r["item_id"]).strip()
        raw = str(r["rating_1_to_5"]).strip()
        if not raw:
            continue
        if not sid or not rater:
            errors.append(f"Row {line}: missing survey_id or rater.")
            continue
        try:
            rating = float(raw)
        except ValueError:
            errors.append(f"Row {line} ({item}): rating '{raw}' is not a number.")
            continue
        if rating not in (1, 2, 3, 4, 5):
            errors.append(f"Row {line} ({item}): rating must be a whole number 1-5, got {raw}.")
            continue
        conf_raw = str(r.get("confidence_1_to_3", "") or "").strip()
        conf = 2.0
        if conf_raw:
            try:
                conf = float(conf_raw)
            except ValueError:
                conf = np.nan
            if conf not in (1, 2, 3):
                errors.append(f"Row {line} ({item}): confidence must be 1-3 or blank, got {conf_raw}.")
                continue
        rows.append({"survey_id": sid, "item_id": item, "rater": rater, "rating": rating, "confidence": conf,
                     "notes": str(r.get("notes", "") or "").strip()})
    return pd.DataFrame(rows), errors


def import_texts(files: dict[str, str], survey_id: str | None = None) -> dict:
    """Validate and store ratings from {filename: csv text}. A file with any bad row is rejected whole."""
    report = {"imported": 0, "files": []}
    valid_items: dict[str, set] = {}
    good = []
    for fname, text in files.items():
        df, errors = parse_csv(text, default_rater=Path(fname).stem.replace("_", " "), survey_id=survey_id)
        if not df.empty:
            for sid in df["survey_id"].unique():
                if sid not in valid_items:
                    valid_items[sid] = set(items(sid)["item_id"]) if _exists("survey_items") else set()
                bad = df[(df["survey_id"] == sid) & ~df["item_id"].isin(valid_items[sid])]
                if not valid_items[sid]:
                    errors.append(f"Unknown survey '{sid}'.")
                for b in bad.itertuples():
                    if valid_items[sid]:
                        errors.append(f"Unknown item_id '{b.item_id}' for survey {sid}.")
            dup = df[df.duplicated(["survey_id", "item_id", "rater"], keep=False)]
            if not dup.empty:
                errors.append(f"Duplicate rows for item(s): {', '.join(sorted(set(dup['item_id'])))}.")
        entry = {"file": fname, "rows": len(df), "errors": errors,
                 "rater": None if df.empty else ", ".join(sorted(df["rater"].unique()))}
        report["files"].append(entry)
        if not errors and not df.empty:
            good.append(df)
    if good:
        allr = pd.concat(good).assign(imported_at=datetime.now())
        with connect() as con:
            con.register("_r", allr)
            con.execute("INSERT OR REPLACE INTO survey_ratings SELECT survey_id, item_id, rater, rating, confidence, notes, imported_at FROM _r")
            con.unregister("_r")
        report["imported"] = len(allr)
    return report


def import_dir(path: Path) -> dict:
    path = Path(path)
    files = [path] if path.is_file() else sorted(path.glob("*.csv"))
    return import_texts({f.name: f.read_text() for f in files})


def ratings(survey_id: str) -> pd.DataFrame:
    return query_df("SELECT * FROM survey_ratings WHERE survey_id = ? AND rating IS NOT NULL", [survey_id])


# ---- 4. analyse ----------------------------------------------------------------

def consensus(r: pd.DataFrame) -> pd.DataFrame:
    """Per item: raw mean, rater-normalised consensus (z-scored within rater, confidence-weighted,
    rescaled to the 1-5 scale), number of raters."""
    if r.empty:
        return pd.DataFrame(columns=["item_id", "mean", "consensus", "n_raters", "sd"])
    r = r.copy()
    r["confidence"] = r["confidence"].fillna(2)
    g = r.groupby("rater")["rating"]
    sd = g.transform(lambda x: x.std(ddof=0))
    r["z"] = np.where((g.transform("size") >= 5) & (sd > 0), (r["rating"] - g.transform("mean")) / sd.replace(0, np.nan), np.nan)
    r["z"] = r["z"].fillna(r["rating"].sub(r["rating"].mean()).div(r["rating"].std(ddof=0) or 1))
    mu, sdall = r["rating"].mean(), r["rating"].std(ddof=0) or 1.0
    out = r.groupby("item_id").apply(lambda d: pd.Series({
        "mean": d["rating"].mean(),
        "consensus": float(np.clip(mu + sdall * np.average(d["z"], weights=d["confidence"]), 1, 5)),
        "n_raters": d["rater"].nunique(), "sd": d["rating"].std(ddof=0)}), include_groups=False).reset_index()
    return out


def icc(matrix: np.ndarray) -> dict:
    """ICC(2,1) and ICC(2,k) (two-way random, absolute agreement) on a complete items x raters matrix."""
    x = np.asarray(matrix, float)
    n, k = x.shape
    if n < 3 or k < 2:
        return {"icc_single": None, "icc_average": None, "n_items": int(n), "n_raters": int(k)}
    gm = x.mean()
    ss_r = k * ((x.mean(1) - gm) ** 2).sum()
    ss_c = n * ((x.mean(0) - gm) ** 2).sum()
    ss_e = ((x - gm) ** 2).sum() - ss_r - ss_c
    msr, msc, mse = ss_r / (n - 1), ss_c / (k - 1), ss_e / ((n - 1) * (k - 1))
    single = (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n)
    avg = (msr - mse) / (msr + (msc - mse) / n)
    return {"icc_single": round(float(single), 4), "icc_average": round(float(avg), 4), "n_items": int(n), "n_raters": int(k)}


def kripp_alpha_interval(r: pd.DataFrame) -> float | None:
    """Krippendorff's alpha (interval metric); handles missing ratings."""
    piv = r.pivot_table(index="item_id", columns="rater", values="rating")
    units = [row.dropna().to_numpy() for _, row in piv.iterrows()]
    units = [u for u in units if len(u) >= 2]
    if len(units) < 3:
        return None
    vals = np.concatenate(units)
    n = len(vals)
    do = sum(((u[:, None] - u[None, :]) ** 2).sum() / (len(u) - 1) for u in units) / n
    de = ((vals[:, None] - vals[None, :]) ** 2).sum() / (n * (n - 1))
    return None if de == 0 else round(float(1 - do / de), 4)


def _sp(a, b) -> float | None:
    a, b = pd.Series(np.asarray(a, float)), pd.Series(np.asarray(b, float))
    m = a.notna() & b.notna()
    if m.sum() < 4 or a[m].nunique() < 2 or b[m].nunique() < 2:
        return None
    return round(float(a[m].rank().corr(b[m].rank())), 4)


def _item_scores(it: pd.DataFrame, seasons: pd.DataFrame, cols=("cis_pct", "tnt_pct", "tnt", "team_effect")) -> pd.DataFrame:
    s = seasons.drop_duplicates(["player_id", "season_year", "team_id"]).set_index(["player_id", "season_year", "team_id"])
    keys = list(zip(it["player_id"], it["season_year"], it["team_id"]))
    out = it[["item_id", "name", "team_name", "season_year", "kind", "player_id"]].copy()
    for c in cols:
        out[c] = s[c].reindex(keys).to_numpy() if c in s else np.nan
    return out


def agreement(survey_id: str | None = None, seasons: pd.DataFrame | None = None) -> dict:
    survey_id = survey_id or latest_id()
    if not survey_id:
        return {"n": 0, "error": "No survey yet. Build one on the Calibration page or with `wbb survey build`."}
    if seasons is None:
        from app.analytics import views
        seasons = views().seasons
    it = items(survey_id)
    r = ratings(survey_id)
    out: dict = {"survey_id": survey_id, "n_items": len(it), "n_ratings": len(r),
                 "raters": sorted(r["rater"].unique().tolist()) if not r.empty else []}
    if r.empty:
        return {**out, "n": 0}
    con = consensus(r)
    sc = _item_scores(it, seasons).merge(con, on="item_id", how="left")
    rated = sc.dropna(subset=["consensus"])
    out["n"] = len(rated)
    # rater agreement
    piv = r.pivot_table(index="item_id", columns="rater", values="rating")
    out["icc"] = icc(piv.dropna().to_numpy()) if piv.shape[1] >= 2 else icc(np.empty((0, 0)))
    out["kripp_alpha"] = kripp_alpha_interval(r)
    # leave-one-rater-out: each rater vs the others' consensus, and the model vs that same consensus,
    # so "human ceiling" and model agreement are measured the same way
    by_item = rated.set_index("item_id")
    loo, model_loo = [], {"cis_pct": [], "tnt_pct": []}
    for rater in piv.columns:
        others = consensus(r[r["rater"] != rater]).set_index("item_id")["consensus"]
        mine = piv[rater].dropna()
        loo.append({"rater": rater, "n": len(mine), "vs_others": _sp(mine, others.reindex(mine.index))})
        for c in model_loo:
            model_loo[c].append(_sp(by_item[c].reindex(others.index), others))
    out["raters_vs_others"] = loo
    mean = lambda xs: (round(float(np.mean([x for x in xs if x is not None])), 4)
                       if any(x is not None for x in xs) else None)
    out["human_ceiling"] = mean([x["vs_others"] for x in loo])
    out["model"] = [
        {"measure": "CIS (raw output)", "spearman": _sp(rated["cis_pct"], rated["consensus"]), "vs_others": mean(model_loo["cis_pct"])},
        {"measure": "TNT (team-neutral talent)", "spearman": _sp(rated["tnt_pct"], rated["consensus"]), "vs_others": mean(model_loo["tnt_pct"])}]
    # biggest disagreements (rank gaps) to discuss with staff
    rated = rated.assign(model_rank=rated["cis_pct"].rank(pct=True), staff_rank=rated["consensus"].rank(pct=True))
    rated["gap"] = (rated["model_rank"] - rated["staff_rank"]) * 100
    cols = ["item_id", "name", "team_name", "season_year", "kind", "consensus", "mean", "n_raters", "sd", "cis_pct", "tnt_pct", "team_effect", "gap"]
    out["items"] = rated[cols].round(2).sort_values("consensus", ascending=False).to_dict("records")
    out["disagreements"] = rated.reindex(rated["gap"].abs().sort_values(ascending=False).index)[cols].head(8).round(2).to_dict("records")
    # cross-team check: same player, program season vs other-school season — does the model order them like staff?
    pairs = []
    for pid, g in rated.groupby("player_id"):
        home, away = g[g["kind"] == "program"], g[g["kind"] == "cross_team"]
        for a, b in itertools.product(home.itertuples(), away.itertuples()):
            if a.consensus == b.consensus:
                continue
            staff = np.sign(a.consensus - b.consensus)
            pairs.append({"name": a.name, "program_season": int(a.season_year), "other": b.team_name, "other_season": int(b.season_year),
                          "staff_prefers_program": bool(staff > 0),
                          "cis_agrees": None if pd.isna(a.cis_pct) or pd.isna(b.cis_pct) else bool(np.sign(a.cis_pct - b.cis_pct) == staff),
                          "tnt_agrees": None if pd.isna(a.tnt_pct) or pd.isna(b.tnt_pct) else bool(np.sign(a.tnt_pct - b.tnt_pct) == staff)})
    out["cross_team"] = {"pairs": pairs, "n": len(pairs),
                         "cis_rate": _rate([p["cis_agrees"] for p in pairs]),
                         "tnt_rate": _rate([p["tnt_agrees"] for p in pairs])}
    return out


def _rate(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


# ---- 5. fit --------------------------------------------------------------------

WEIGHT_KEYS = ("w_wins", "w_impact", "w_context", "w_defense", "w_talent")


def _weight_grid(step: float = 0.2):
    n = int(round(1 / step))
    for combo in itertools.product(range(n + 1), repeat=len(WEIGHT_KEYS) - 1):
        last = n - sum(combo)
        if last < 0:
            continue
        yield dict(zip(WEIGHT_KEYS, [c / n for c in (*combo, last)]))


def fit(survey_id: str | None = None, step: float = 0.2, folds: int = 5, seed: int = 0) -> dict:
    """Weights + tier cut-offs that best match the staff consensus, with k-fold CV."""
    from app.analytics import data_version
    from app.calibration import _components
    from app.features.success import active_settings, apply_weights

    survey_id = survey_id or latest_id()
    if not survey_id:
        return {"error": "No survey yet."}
    r = ratings(survey_id)
    if r.empty:
        return {"error": "No ratings imported yet."}
    con = consensus(r)
    it = items(survey_id).merge(con, on="item_id")
    if len(it) < 15:
        return {"error": f"Only {len(it)} rated items; need at least 15 to fit."}
    comp = _components(data_version())
    base = active_settings()
    keys = list(zip(it["player_id"], it["season_year"], it["team_id"]))
    combos = list(_weight_grid(step))
    # season percentile of every item under every weight combo
    scores = np.empty((len(combos), len(it)))
    for i, w in enumerate(combos):
        s = apply_weights(comp, {**base, **w}).drop_duplicates(["player_id", "season_year", "team_id"]).set_index(
            ["player_id", "season_year", "team_id"])["cis_pct"]
        scores[i] = s.reindex(keys).to_numpy()
    y = it["consensus"].to_numpy()
    penalty = np.array([sum(abs(w[k] - base.get(k, 0)) for k in WEIGHT_KEYS) for w in combos])

    def rho(idx):
        return np.array([_sp(scores[i, idx], y[idx]) or -1 for i in range(len(combos))])

    all_idx = np.arange(len(it))
    full = rho(all_idx)
    best = int(np.argmax(full - 0.05 * penalty))
    cur = next((i for i, w in enumerate(combos) if all(abs(w[k] - base.get(k, 0)) < 1e-9 for k in WEIGHT_KEYS)), None)
    cur_rho = _sp(apply_weights(comp, base).drop_duplicates(["player_id", "season_year", "team_id"]).set_index(
        ["player_id", "season_year", "team_id"])["cis_pct"].reindex(keys).to_numpy(), y)
    # k-fold CV: choose on train folds, score on the held-out fold
    rng = np.random.default_rng(seed)
    fold = rng.permutation(len(it)) % folds
    cv_best, cv_cur = [], []
    cur_scores = apply_weights(comp, base).drop_duplicates(["player_id", "season_year", "team_id"]).set_index(
        ["player_id", "season_year", "team_id"])["cis_pct"].reindex(keys).to_numpy()
    for f in range(folds):
        tr, te = all_idx[fold != f], all_idx[fold == f]
        j = int(np.argmax(rho(tr) - 0.05 * penalty))
        cv_best.append(_sp(scores[j, te], y[te]))
        cv_cur.append(_sp(cur_scores[te], y[te]))
    mean = lambda xs: None if not [x for x in xs if x is not None] else round(float(np.mean([x for x in xs if x is not None])), 4)
    tiers = fit_tiers(scores[best], y)
    best_st = {**base, **combos[best], **tiers}
    cv_gain = (mean(cv_best) or 0) - (mean(cv_cur) or 0)
    note = None
    if cv_gain < 0.02:
        note = ("Cross-validated agreement barely improves (or worsens) over the current weights, so the "
                "suggested change is likely noise. Keep the current weights or add raters/items.")
    return {"survey_id": survey_id, "n_items": len(it), "best": best_st, "spearman": round(float(full[best]), 4),
            "current_spearman": cur_rho, "cv_spearman": mean(cv_best), "cv_current_spearman": mean(cv_cur),
            "combinations": len(combos), "tiers": tiers, "note": note, "current_in_grid": cur is not None}


def fit_tiers(score: np.ndarray, consensus_: np.ndarray) -> dict:
    """Tier cut-offs (percentiles) that best match the staff bands: 1-2 Reserve, 3 Rotation, 4 Starter, 5 Star."""
    band = np.clip(np.rint(consensus_), 1, 5)
    target = np.select([band >= 5, band >= 4, band >= 3], [3, 2, 1], 0)
    m = ~np.isnan(score)
    s, t = score[m], target[m]
    best, best_acc = None, -1.0
    for rot in range(20, 75, 5):
        for sta in range(rot + 5, 95, 5):
            for star in range(sta + 5, 100, 3):
                pred = np.select([s >= star, s >= sta, s >= rot], [3, 2, 1], 0)
                acc = float((pred == t).mean()) - 0.002 * abs(rot - 40) / 5 - 0.002 * abs(sta - 70) / 5 - 0.002 * abs(star - 90) / 3
                if acc > best_acc:
                    best, best_acc = (rot, sta, star), acc
    rot, sta, star = best
    pred = np.select([s >= star, s >= sta, s >= rot], [3, 2, 1], 0)
    return {"tier_rotation": float(rot), "tier_starter": float(sta), "tier_star": float(star),
            "tier_accuracy": round(float((pred == t).mean()), 4)}
