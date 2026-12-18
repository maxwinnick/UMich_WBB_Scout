"""`wbb quality ...`: data-quality checks."""

from __future__ import annotations

import typer
from rich import print
from rich.table import Table

app = typer.Typer(no_args_is_help=True, help="Data-quality checks")


@app.command()
def check():
    """Run every data-quality check; refresh qa_issues and per-player confidence."""
    from app.quality import run_checks

    res = run_checks()
    t = Table("check", "error", "warn", "info")
    for c, sev in sorted(res["by_check"].items()):
        t.add_row(c, str(sev.get("error", 0)), str(sev.get("warn", 0)), str(sev.get("info", 0)))
    print(t)
    print({k: v for k, v in res.items() if k != "by_check"})


@app.command()
def issues(check_name: str | None = typer.Option(None, "--check"), severity: str | None = None, limit: int = 20):
    """List open issues."""
    from app.quality import list_issues

    for i in list_issues(check=check_name, severity=severity, status="open", limit=limit):
        print(f"[{i['severity']}] {i['check_name']} {i['entity_type']}:{i['entity_id']} {i['entity_name'] or ''} {i['details']}")
