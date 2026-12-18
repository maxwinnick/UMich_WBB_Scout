"""`wbb rosters ...`: official athletic-department rosters and eligibility."""

from __future__ import annotations

import typer
from rich import print
from rich.table import Table

app = typer.Typer(no_args_is_help=True, help="Official rosters (team sites + Wayback) and eligibility")


def _years(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    if "-" in spec:
        a, b = spec.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(",")]


@app.command()
def sites(workers: int = 8, only_missing: bool = typer.Option(False, help="re-probe only teams not yet 'ok'")):
    """Probe each D1 team's athletics site and write data/reference/team_sites.csv (+ coverage report)."""
    from app.etl.ingest_rosters import SITES_CSV, build_sites

    df = build_sites(workers, only_missing)
    print(f"wrote {SITES_CSV}")
    print(df["status"].value_counts().to_string())
    print(df["platform"].replace("", "-").value_counts().to_string())
    gaps = df[df["status"] != "ok"]
    if not gaps.empty:
        t = Table("team", "domain", "status", "note")
        for g in gaps.itertuples():
            t.add_row(g.name, g.domain, g.status, g.note)
        print(t)


@app.command()
def fetch(years: str = typer.Option(None, help="season years (spring), e.g. 2020-2027; default all"),
          team: list[str] = typer.Option(None, help="team id or Synergy full name; repeatable"),  # noqa: B008
          workers: int = 6, refresh: bool = False,
          retry_missing: bool = typer.Option(False, help="try seasons that were missing last time again"),
          load: bool = typer.Option(True, help="parse the cache into DuckDB afterwards"),
          max_minutes: float = typer.Option(None, help="stop starting new seasons after this many minutes")):
    """Fetch rosters (live site first, Wayback fallback). Resumable: cached seasons are skipped."""
    from app.etl.ingest_rosters import fetch_all
    from app.etl.ingest_rosters import load as do_load

    print(fetch_all(_years(years), workers, team or None, refresh, retry_missing, max_minutes=max_minutes))
    if load:
        print(do_load())


@app.command("load")
def load_cmd(link: bool = True):
    """Parse cached roster pages into official_rosters / roster_coverage and link to Synergy people."""
    from app.etl.ingest_rosters import load

    print(load(link))


@app.command()
def coverage():
    """Team-season coverage and link rate by season."""
    from app.rosters_checks import coverage_summary

    s = coverage_summary()
    t = Table("season", "teams", "found", "site", "wayback", "players", "linked %")
    for r in s["by_season"]:
        t.add_row(str(r["season_year"]), str(r["teams"]), str(r["found"]), str(r["site"]), str(r["wayback"]),
                  str(r["players"]), f"{r['linked_pct']:.1f}")
    print(t)
    print({k: v for k, v in s.items() if k != "by_season"})


@app.command()
def eligibility(team: str, season_year: int = 2026):
    """Eligibility status for one team's players after a season (team id or full name)."""
    from app.eligibility import team_eligibility

    t = Table("name", "class", "used", "left", "status", "evidence")
    for r in team_eligibility(team, season_year):
        t.add_row(r["name"], str(r.get("class_code") or ""), str(r.get("seasons_used") or ""),
                  str(r.get("eligibility_left") if r.get("eligibility_left") is not None else ""), r["status"],
                  "; ".join(r.get("evidence") or [])[:90])
    print(t)
