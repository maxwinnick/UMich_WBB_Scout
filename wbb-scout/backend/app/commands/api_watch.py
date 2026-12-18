"""`wbb api-watch`: what Synergy has added to its API since the last check."""

from __future__ import annotations

from rich import print


def api_watch():
    """Compare Synergy's published API with the copy saved last time and list new endpoints and fields."""
    from app.api_watch import run

    r = run()
    if r["first_run"]:
        print(f"Saved a first copy of the Synergy API ({r['total']} endpoints, filters and fields). Changes are reported from the next run.")
        return
    print(f"Synergy API: {len(r['added'])} added, {len(r['removed'])} removed since the last check.")
    for x in r["added"][:60]:
        print(f"  [green]+[/green] {x}")
    for x in r["removed"][:30]:
        print(f"  [red]-[/red] {x}")


commands = [api_watch]
