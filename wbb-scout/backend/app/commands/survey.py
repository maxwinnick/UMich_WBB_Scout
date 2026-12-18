"""`wbb survey ...`: staff calibration survey (1-5 output ratings), and `wbb validate`."""

from __future__ import annotations

from pathlib import Path

import typer
from rich import print
from rich.table import Table

from app.config import ROOT

app = typer.Typer(no_args_is_help=True, help="Staff calibration survey: build, export CSVs, import, analyse, fit")
SURVEY_DIR = ROOT / "data" / "surveys"


@app.command()
def build(n: int = typer.Option(50, help="program player-seasons to sample"),
          cross: int = typer.Option(10, help="extra seasons of the same players at other schools"),
          seed: int = 7, team_id: str = typer.Option("54457ddd300969b132fd05f0", help="Synergy team id (default Michigan)"),
          note: str = ""):
    """Draw a stratified sample of player-seasons and save it as a new survey."""
    from app.survey import build_sample

    out = build_sample(n=n, cross=cross, seed=seed, team_id=team_id, note=note)
    t = Table("item", "player", "season", "team", "kind")
    for r in out["items"]:
        t.add_row(r["item_id"], r["name"], str(r["season_year"]), r["team_name"], r["kind"])
    print(t)
    print(f"[green]Survey {out['survey_id']}[/green] with {len(out['items'])} items. Next: wbb survey export --raters \"Name1,Name2\"")


@app.command("export")
def export_(raters: str = typer.Option(..., help="comma-separated rater names"), survey_id: str = typer.Option(None),
            out: Path = typer.Option(SURVEY_DIR, help="output folder")):
    """Write one CSV per rater (no model scores, rows shuffled per rater)."""
    from app.survey import export_files, latest_id

    sid = survey_id or latest_id()
    if not sid:
        raise typer.BadParameter("No survey yet: run `wbb survey build` first.")
    for p in export_files(sid, [r.strip() for r in raters.split(",") if r.strip()], out):
        print(p)


@app.command("import")
def import_(path: Path = typer.Argument(..., help="a returned CSV or a folder of them")):
    """Validate and store returned ratings. Files with any bad row are rejected whole."""
    from app.survey import import_dir

    rep = import_dir(path)
    for f in rep["files"]:
        status = "[red]rejected[/red]" if f["errors"] else "[green]ok[/green]"
        print(f"{f['file']}: {status} ({f['rows']} ratings, rater {f['rater']})")
        for e in f["errors"]:
            print(f"   - {e}")
    print(f"Imported {rep['imported']} ratings.")


@app.command()
def report(survey_id: str = typer.Option(None)):
    """Rater agreement and model-vs-staff agreement."""
    from app.survey import agreement

    a = agreement(survey_id)
    if not a.get("n"):
        print(a.get("error") or "No ratings imported yet.")
        return
    print(f"Survey {a['survey_id']}: {a['n']} rated items, raters {', '.join(a['raters'])}")
    print(f"Rater agreement: ICC(2,1)={a['icc']['icc_single']}  ICC(2,k)={a['icc']['icc_average']}  "
          f"Krippendorff alpha={a['kripp_alpha']}  human ceiling (rater vs others)={a['human_ceiling']}")
    for m in a["model"]:
        print(f"  {m['measure']}: Spearman vs consensus {m['spearman']}; vs leave-one-out consensus {m['vs_others']} "
              f"(compare to human ceiling)")
    ct = a["cross_team"]
    print(f"Cross-team pairs: {ct['n']}  CIS agrees {ct['cis_rate']}  TNT agrees {ct['tnt_rate']}")
    t = Table("item", "player", "season", "staff", "CIS pct", "TNT pct", "gap")
    for r in a["disagreements"]:
        t.add_row(r["item_id"], r["name"], str(r["season_year"]), str(r["consensus"]), str(r["cis_pct"]), str(r["tnt_pct"]), str(r["gap"]))
    print(t)


@app.command()
def fit(survey_id: str = typer.Option(None), apply: bool = typer.Option(False, help="save the fitted settings")):
    """Grid-search CIS weights + tier cut-offs against the staff consensus (5-fold CV)."""
    from app.survey import fit as fit_

    out = fit_(survey_id)
    if "error" in out:
        print(f"[red]{out['error']}[/red]")
        return
    print({k: v for k, v in out.items() if k != "best"})
    print({k: round(out["best"][k], 3) for k in ("w_wins", "w_impact", "w_context", "w_defense", "w_talent",
                                                  "tier_rotation", "tier_starter", "tier_star")})
    if apply:
        from app.calibration import apply as apply_

        apply_(out["best"])
        print("[green]Applied.[/green]")


def validate(save: bool = typer.Option(True, help="store results for the Calibration page")):
    """Out-of-sample checks: does CIS or Team-Neutral Talent better measure talent?"""
    from app.model_validation import run

    out = run(save=save)
    tr = out["transfer"]
    t = Table("measure", "-> next team (team-neutral)", "-> next team CIS", f"low-minute players (n={tr['n_low_minutes']})",
              title=f"Transfer test: {tr['n']} moves after {tr['split']}, model fit on earlier moves only")
    for r in tr["rows"]:
        t.add_row(r["measure"], str(r["next_team_neutral"]), str(r["next_team_cis"]), str(r["low_minutes_next_neutral"]))
    print(t)
    print(f"  fit on earlier moves: {tr['fit']}")
    st = out["stability"]
    print(f"Year-over-year, same team (n={st['n']}): " + ", ".join(f"{r['measure']} {r['next_season']}" for r in st["rows"]))
    w = out["wnba"]
    print(f"WNBA AUC (n={w.get('n')}, {w.get('n_wnba')} reached): " + ", ".join(f"{r['measure']} {r['wnba_auc']}" for r in w["rows"]))
    sv = out["survey"]
    if sv.get("n"):
        print(f"Survey (n={sv['n']}): " + ", ".join(f"{m['measure']} {m['spearman']}" for m in sv["model"])
              + f"; human ceiling {sv['human_ceiling']}")
    else:
        print("Survey: no ratings yet.")


commands = [validate]
