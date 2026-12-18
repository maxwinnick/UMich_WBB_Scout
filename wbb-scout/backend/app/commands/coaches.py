"""`wbb coaches ...`: coaching staffs from official roster pages -> identities, carousel, trees."""

from __future__ import annotations

import typer
from rich import print

from app.commands.rosters import _years

app = typer.Typer(no_args_is_help=True, help="Coaching staffs (from official roster/coaches pages)")


@app.command()
def fetch(years: str = typer.Option(None, help="season years (spring), e.g. 2020-2027; default all"),
          team: list[str] = typer.Option(None, help="team id or Synergy full name; repeatable"),  # noqa: B008
          workers: int = 6, max_minutes: float = typer.Option(None, help="stop starting new seasons after this"),
          retry_missing: bool = typer.Option(False, help="try seasons again that found no coaches page last time"),
          complete: bool = typer.Option(False, help="also fetch where the roster page already lists some staff, "
                                                    "to add support staff it leaves out"),
          conference: str = typer.Option(None, help="every team in this conference, e.g. 'Big Ten'")):
    """Backfill coaches pages for cached roster seasons that list no staff (resumable; misses remembered)."""
    from app.coaches import fetch_missing

    teams = list(team or [])
    if conference:
        from app.etl.ingest_rosters import read_sites

        sites = read_sites()
        teams += sites.loc[sites["conference"].str.lower() == conference.lower(), "team_id"].tolist()
        if not teams:
            raise typer.BadParameter(f"no teams found for conference {conference!r}")
    print(fetch_missing(teams or None, _years(years), workers, max_minutes, retry_missing=retry_missing, complete=complete))


@app.command()
def build():
    """Rebuild coaches / tenures / moves / tree edges from official_staff (run after `wbb rosters load`)."""
    from app.coaches import build as run

    print(run())


@app.command()
def load():
    """Parse staff from the roster cache into official_staff (rosters untouched) and rebuild coach tables."""
    from app.etl.ingest_rosters import load_staff as run

    print(run())
