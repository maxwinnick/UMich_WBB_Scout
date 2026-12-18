"""`wbb` command-line entry point."""

from __future__ import annotations

import typer
from rich import print
from rich.table import Table

app = typer.Typer(no_args_is_help=True, help="WBB Scout data pipeline")


@app.command()
def synergy_check():
    """Verify Synergy credentials and list the leagues your key can see."""
    from app.sources.synergy import SynergyClient

    syn = SynergyClient()
    t = Table("league id", "name", "abbr")
    for lg in syn.leagues():
        t.add_row(str(lg.get("id")), str(lg.get("name")), str(lg.get("abbr")))
    print(t)
    print("[green]Auth OK.[/green] Pick the NCAA women's league id and run: wbb ingest-synergy --league <id>")


@app.command()
def synergy_seasons(league: str):
    """List seasons for a league."""
    from app.sources.synergy import SynergyClient

    for s in SynergyClient().seasons(league):
        print(s.get("id"), s.get("name"))


@app.command()
def ingest_synergy(league: str = typer.Option("54457dce300969b132fcfb38", help="Synergy league id (default: College Women)"),
                   from_year: int = 2020, to_year: int = typer.Option(None), play_types: bool = True,
                   roles: bool = True):
    """Pull player seasons, impact, roles, play types, team context, transfer statuses (NCAA DI)."""
    from app.etl.ingest_synergy import ingest_league

    print(ingest_league(league, from_year, play_types, to_year, roles))


@app.command()
def ingest_espn(years: str = typer.Option("2019-2026", help="e.g. 2019-2026 or 2021,2022")):
    """ESPN recruiting classes (core API)."""
    from app.etl.ingest_public import ingest_recruits

    print(ingest_recruits(_years(years)))


@app.command()
def ingest_transfers(years: str = typer.Option("2020-2026", help="season years (spring) to scan")):
    """Derive transfers from ESPN team changes (wehoop parquet) + data/manual/portal_rankings.csv."""
    from app.etl.ingest_public import ingest_season_teams

    print(ingest_season_teams(_years(years)))


@app.command()
def ingest_roles(league: str = "54457dce300969b132fcfb38"):
    """Tag player-seasons with Synergy offensive roles (run after ingest-synergy)."""
    from app.etl.ingest_synergy import ingest_roles as run

    print(run(league))


@app.command()
def ingest_careers(workers: int = 16, refresh: bool = False):
    """Stitch per-school Synergy ids into careers (+ AAU/WNBA history)."""
    from app.etl.ingest_careers import ingest_careers as run

    run(workers, refresh)


@app.command()
def ingest_team_style(season: list[str] = typer.Option(None, help="season id(s); default all")):
    """Team offensive + defensive play-type stats (how each team plays)."""
    from app.etl.ingest_team_style import ingest_team_play_types

    print(ingest_team_play_types(season))


@app.command()
def ingest_events(season_year: int = typer.Option(..., help="e.g. 2026 for 2025-26"), workers: int = 12,
                  refresh: bool = False):
    """Possession events (shot charts, situations, lineups) for every D1 team in a season."""
    from app.etl.ingest_events import ingest_season_events

    print(ingest_season_events(season_year, workers, refresh))


@app.command()
def ingest_deep(years: str = typer.Option("2020-2026")):
    """Full player box, defensive play types, full team adjusted stats, Synergy comps + projections."""
    from app.etl.ingest_deep import run_all

    print(run_all(_years(years)))


@app.command()
def ingest_hometowns(workers: int = 6):
    """ESPN hometown + height for every D1 player, and Census city coordinates."""
    from app.etl.ingest_hometowns import ingest_athletes, ingest_teams, load_gazetteer

    print(len(load_gazetteer()), "gazetteer places")
    print(ingest_athletes(workers=workers))
    print(ingest_teams(workers=workers))


@app.command()
def link():
    """Fuzzy-link ESPN recruits to Synergy player ids."""
    from app.etl.ingest_public import link_to_synergy

    print(link_to_synergy())


@app.command()
def seed_demo():
    """Load the synthetic demo dataset (fake names) so the UI has something to show."""
    from app.demo import build

    print(build())


@app.command()
def reset_demo():
    """Remove demo rows."""
    from app.demo import wipe

    wipe()
    print("demo data removed")


@app.command()
def serve(port: int = 8000, reload: bool = True):
    import uvicorn

    uvicorn.run("app.api.main:app", port=port, reload=reload)


def _years(spec: str) -> list[int]:
    if "-" in spec:
        a, b = spec.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(",")]


def _mount_command_modules() -> None:
    """Every app/commands/<area>.py that defines `app = typer.Typer()` becomes `wbb <area> ...`,
    and any module-level `commands = [fn, ...]` are added as top-level commands."""
    import importlib
    import pkgutil

    from app import commands

    for m in sorted(pkgutil.iter_modules(commands.__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"app.commands.{m.name}")
        if isinstance(getattr(mod, "app", None), typer.Typer):
            app.add_typer(mod.app, name=m.name.replace("_", "-"))
        for fn in getattr(mod, "commands", []):
            app.command()(fn)


_mount_command_modules()

if __name__ == "__main__":
    app()
