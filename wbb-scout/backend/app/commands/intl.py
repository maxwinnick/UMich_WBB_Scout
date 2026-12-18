"""`wbb intl ...`: FIBA women's national-team ingest and the international -> D1 translation model."""

from __future__ import annotations

import typer
from rich import print

app = typer.Typer(no_args_is_help=True, help="International (FIBA Women) players projected to D1")


@app.command()
def ingest(from_year: int = 2014, to_year: int = typer.Option(None), workers: int = 4, refresh: bool = False,
           play_types: bool = True, careers: bool = True):
    """Competitions, games, per-competition box scores, careers (D1 links), play types. Resumable."""
    from app.etl.ingest_intl import ingest_intl

    ingest_intl(from_year, to_year, workers, refresh, play_types, careers)


@app.command()
def split(workers: int = 4):
    """Re-pull per-competition lines for players listed in several competitions in one season."""
    from app.etl.ingest_intl import split_multi_comp

    print(split_multi_comp(workers=workers))


@app.command()
def clubs(from_year: int = 2021, refresh: bool = False):
    """Club season lines (leagues outside the US) for FIBA players, shown on their player pages."""
    from app.etl.ingest_intl import ingest_clubs

    ingest_clubs(from_year, refresh)


@app.command()
def probe_juniors():
    """Check whether Synergy's "International Juniors" league has any women's players."""
    from app.etl.ingest_intl import probe_international_juniors

    print(probe_international_juniors())


@app.command()
def model():
    """Fit the translation model, validate leave-one-season-out, write intl_* tables."""
    from app.intl_model import build

    print(build())
