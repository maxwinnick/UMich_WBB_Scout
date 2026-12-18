"""`wbb pathways ...`: Synergy grassroots circuits, high school and the WNBA."""

from __future__ import annotations

import typer
from rich import print

app = typer.Typer(no_args_is_help=True, help="Grassroots circuits, high school and WNBA lines from Synergy")


@app.command()
def ingest(levels: str = "grassroots,high_school,pro,juco,club,college", from_year: int = 2010, workers: int = 4, refresh: bool = False,
           play_types: bool = True):
    """Box scores, careers, projections, roles and play types per league season. Resumable."""
    from app.etl.ingest_pathways import ingest_pathways

    ingest_pathways(tuple(x.strip() for x in levels.split(",") if x.strip()), from_year, workers, refresh, play_types)


@app.command()
def people():
    """Rebuild the per-person summary (D1 and ESPN links) without calling Synergy."""
    from app.pathways import build_players

    print({"people": build_players()})
