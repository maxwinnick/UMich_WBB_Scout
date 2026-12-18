"""`wbb setup`: build (or refresh) the local database by chaining the ingest commands in app/cli.py.

Resumable: each finished step is recorded in <db dir>/setup_state.json and skipped on the next run, so an interrupted
setup (Ctrl-C, laptop sleep, Synergy throttling) picks up where it stopped. Throttle-aware: Synergy slows to 15–60 s
per request under heavy use, so we time a probe request first and drop to fewer parallel workers when it is slow.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime

import typer
from rich import print

from app.capabilities import CAPABILITIES, DEFAULT, parse
from app.config import current_season, get_settings

LOG_DIR = get_settings().db_path.parent / "logs"
STATE = get_settings().db_path.parent / "setup_state.json"
COVERAGE = get_settings().db_path.parent / "setup_coverage.json"
FIRST_YEAR = 2020  # 2019-20: the first season the app models
SLOW_PROBE_S = 8.0


@dataclass(frozen=True)
class Step:
    label: str
    args: list[str]
    capability: str = "core"
    # SQL returning one count. An ingest can exit 0 after swallowing every source failure, so a clean exit with
    # nothing in the table is treated as a failed step (or a warning when `required` is False).
    check: str | None = None
    required: bool = True
    tag: str = ""  # extra text in the resume key, for steps that must run again when the capability set grows

    @property
    def key(self) -> str:  # worker counts change with throttling; they must not make a finished step look new
        return " ".join(a for a in self.args if a not in ("--workers", "3", "4")) + (f" [{self.tag}]" if self.tag else "")


def plan(years: list[int], throttled: bool = False, capabilities: list[str] | None = None,
         validate: bool = False) -> list[Step]:
    caps = capabilities or DEFAULT
    a, b = min(years), max(years)
    yr = f"{a}-{b}" if a != b else str(a)
    workers = ["--workers", "3"] if throttled else []
    live = "player_id NOT LIKE 'demo-%'"
    steps = [
        Step("Check Synergy credentials", ["synergy-check"]),
        Step("ESPN recruiting classes", ["ingest-espn", "--years", f"2019-{b}"],
             check="SELECT count(*) FROM recruits WHERE source = 'espn'"),
        Step("ESPN team changes (transfers)", ["ingest-transfers", "--years", f"{FIRST_YEAR}-{b}"],
             check="SELECT count(*) FROM espn_athlete_seasons"),
        Step("Synergy player + team seasons", ["ingest-synergy", "--from-year", str(a), "--to-year", str(b), "--no-roles"],
             check=f"SELECT count(*) FROM syn_player_seasons WHERE {live} AND season_year BETWEEN {a} AND {b}"),
        Step("Synergy offensive roles", ["ingest-roles"]),
        Step("Synergy careers (AAU, WNBA, ids)", ["ingest-careers", *(["--workers", "4"] if throttled else [])],
             check="SELECT count(*) FROM syn_career_items"),
        Step("Team play-type style", ["ingest-team-style"], check="SELECT count(*) FROM syn_team_play_types"),
    ]
    if "events" in caps:
        # the newest season may simply not have games yet, so an empty result there is a warning, not a failure
        steps += [Step(f"Possession events {y}", ["ingest-events", "--season-year", str(y), *workers], "events",
                       check="SELECT count(*) FROM syn_events e JOIN syn_seasons s USING (season_id) "
                             f"WHERE s.year = {y}", required=y < current_season()) for y in years]
        steps.append(Step("Box, defense, comps, projections", ["ingest-deep", "--years", yr], "events"))
    steps += [
        Step("Hometowns + campuses (ESPN)", ["ingest-hometowns", *(["--workers", "3"] if throttled else [])]),
        Step("Link recruits to Synergy", ["link"],
             check="SELECT count(*) FROM recruits WHERE synergy_player_id IS NOT NULL AND source = 'espn'"),
        Step("Remove demo rows", ["reset-demo"]),
    ]
    if "rosters" in caps:
        steps += [
            Step("Official rosters (team sites)", ["rosters", "fetch", "--years", yr], "rosters",
                 check=f"SELECT count(*) FROM official_rosters WHERE season_year BETWEEN {a} AND {b}"),
            Step("Coaching staff pages", ["coaches", "fetch", "--years", yr], "rosters"),
            Step("Coaches, tenures, coaching trees", ["coaches", "load"], "rosters", check="SELECT count(*) FROM coaches"),
        ]
    for cap in ("grassroots", "college", "pro"):
        if cap in caps:
            steps.append(Step(CAPABILITIES[cap]["label"], ["pathways", "ingest", "--levels", CAPABILITIES[cap]["levels"], *workers],
                              cap, check="SELECT count(*) FROM syn_path_box", required=False))
    if "intl" in caps:
        steps += [
            Step("International competitions", ["intl", "ingest", *(["--workers", "3"] if throttled else [])], "intl",
                 check="SELECT count(*) FROM syn_intl_box"),
            Step("International multi-competition lines", ["intl", "split", *workers], "intl"),
            Step("International club seasons", ["intl", "clubs"], "intl", required=False,
                 check="SELECT count(*) FROM syn_intl_club_box"),
            Step("International translation model", ["intl", "model"], "intl", check="SELECT count(*) FROM intl_players"),
        ]
    # always last, so the checks see everything built above; tagged so adding a capability later runs them again
    # what has Synergy added to its API since we last looked? (new endpoints and fields worth loading)
    steps.append(Step("Synergy API changes", ["api-watch"], required=False))
    steps.append(Step("Data-quality checks", ["quality", "check"], tag="+".join(caps)))
    if validate:
        steps.append(Step("Model validation", ["validate"], tag="+".join(caps)))
    return steps


def _check(step: Step) -> tuple[bool, str]:
    """(ok, message) for a step that exited cleanly: did it leave the rows it exists to produce?"""
    if not step.check:
        return True, ""
    from app.db import query_df

    n = int(query_df(step.check).iloc[0, 0])
    if n:
        return True, f"{n:,} rows"
    return (not step.required), "exited cleanly but stored no rows"


def _record_coverage(scope: str, capabilities: list[str]) -> dict:
    """Row counts per capability plus open QA findings, saved next to the database for setup_status and support."""
    from app.capabilities import row_counts
    from app.db import query_df

    qa = dict(query_df("SELECT severity, count(*) n FROM qa_issues WHERE status = 'open' GROUP BY 1").values.tolist())
    cov = {"recorded_at": datetime.now().isoformat(timespec="seconds"), "seasons": scope, "capabilities": row_counts(capabilities),
           "open_qa_findings": {k: int(v) for k, v in qa.items()}}
    COVERAGE.write_text(json.dumps(cov, indent=2))
    return cov


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def _probe_synergy() -> float | None:
    """Seconds for one cheap Synergy request, retries included (None if credentials are missing or it fails)."""
    if not get_settings().synergy_configured:
        return None
    from app.sources.synergy import SynergyClient

    try:
        with SynergyClient() as client:
            return client.ping()
    except Exception:  # noqa: BLE001 - a failed probe just means no throttle info
        return None


def setup(quick: bool = typer.Option(False, "--quick", help="Current + previous season (~1–2 h unthrottled)."),
          full: bool = typer.Option(False, "--full", help=f"Every season {FIRST_YEAR - 1}-{str(FIRST_YEAR)[2:]} → now (several hours)."),
          current_only: bool = typer.Option(False, "--current-only", help="Just the current season (used by refresh)."),
          restart: bool = typer.Option(False, "--restart", help="Ignore saved progress and run every step again."),
          update: bool = typer.Option(False, "--update", help="Weekly update: the current season only, run again even if "
                                      "it was done before. Finished seasons and other progress are kept."),
          with_: str = typer.Option(None, "--with", help="Datasets to build, comma-separated: "
                                    f"{', '.join(CAPABILITIES)}, or all. Default: {','.join(DEFAULT)}."),
          only: str = typer.Option(None, help="Run only steps whose command contains this text, e.g. 'ingest-espn'."),
          dry_run: bool = typer.Option(False, "--dry-run", help="Print the plan and exit.")):
    """Build or refresh the local database from Synergy + ESPN (resumable; safe to re-run)."""
    cur = current_season()
    current_only = current_only or update
    years = [cur] if current_only else list(range(FIRST_YEAR, cur + 1)) if full else [cur - 1, cur]
    if not (quick or full or current_only):
        print("[yellow]No scope given; using --quick (current + previous season). Use --full for every season.[/yellow]")
    scope = f"{min(years)}-{max(years)}"

    s = get_settings()
    if not s.synergy_configured:
        print("[red]Synergy credentials are missing.[/red] Set SYNERGY_CLIENT_ID / SYNERGY_CLIENT_SECRET "
              "(the plugin passes them from its settings; for dev, put them in wbb-scout/.env).")
        if not dry_run:
            raise typer.Exit(1)

    probe = None if dry_run else _probe_synergy()
    throttled = probe is not None and probe > SLOW_PROBE_S
    if probe is not None:
        print(f"Synergy probe: {probe:.1f} s/request" + (" — [yellow]throttled; using fewer workers. Progress is saved, "
              "so you can stop (Ctrl-C) and re-run later.[/yellow]" if throttled else "."))

    try:
        caps = parse(with_)
    except ValueError as e:
        print(f"[red]{e}[/red]")
        raise typer.Exit(2) from e
    state = {} if restart else _load_state()
    if update:
        state.pop(scope, None)   # only this scope starts over; a full build's finished steps stay finished
    done = state.setdefault(scope, {})
    steps = [st for st in plan(years, throttled, caps, validate=full) if not only or only in " ".join(st.args)]
    print(f"[bold]wbb setup[/bold] seasons {scope} → {s.db_path}")
    for c in caps:
        print(f"  [bold]{CAPABILITIES[c]['label']}[/bold] → {', '.join(CAPABILITIES[c]['pages'])}")
    skipped = [c for c in CAPABILITIES if c not in caps]
    if skipped:
        print(f"  [dim]Not included (add with --with): {', '.join(skipped)}[/dim]")
    for i, st in enumerate(steps, 1):
        mark = "[green]done[/green]" if st.key in done else "todo"
        print(f"  {i:>2}. {st.label:<38} wbb {' '.join(st.args)}  {mark}")
    if dry_run:
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"setup-{datetime.now():%Y%m%d-%H%M%S}.log"
    t0 = time.time()
    warnings: list[str] = []
    for i, step in enumerate(steps, 1):
        if step.key in done:
            continue
        print(f"\n[bold]{i}/{len(steps)} {step.label}[/bold]  (wbb {' '.join(step.args)})")
        st = time.time()
        with open(log_path, "a") as fh:
            fh.write(f"\n=== {datetime.now().isoformat()} wbb {' '.join(step.args)}\n")
            fh.flush()
            proc = subprocess.Popen([sys.executable, "-m", "app.cli", *step.args], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:  # type: ignore[union-attr]
                fh.write(line)
                sys.stdout.write("    " + line)
            code = proc.wait()
        mins = (time.time() - st) / 60
        if code != 0:
            print(f"[red]Step failed (exit {code}) after {mins:.1f} min.[/red] Log: {log_path}\n"
                  "Re-run the same command to resume from this step. If Synergy timed out, it is probably "
                  "throttling — wait a while (or run overnight) and resume.")
            raise typer.Exit(code)
        ok, note = _check(step)
        if not ok:
            print(f"[red]Step {note}[/red] after {mins:.1f} min, so it is not marked done. Log: {log_path}\n"
                  "The source may have been unreachable or returned nothing. Re-run the same command to try this step again.")
            raise typer.Exit(1)
        if step.check and "no rows" in note:
            warnings.append(f"{step.label}: {note}")
            print(f"[yellow]![/yellow] {step.label} {note} — continuing; not marked done, so the next run tries it again.")
            continue
        done[step.key] = datetime.now().isoformat(timespec="seconds")
        _save_state(state)
        print(f"[green]✓[/green] {step.label} ({mins:.1f} min{', ' + note if note else ''})")
    cov = _record_coverage(scope, caps)
    print(f"\n[bold green]Setup complete[/bold green] in {(time.time() - t0) / 60:.0f} min.")
    for c in caps:
        print(f"  {CAPABILITIES[c]['label']}: " + ", ".join(f"{t} {n:,}" for t, n in cov["capabilities"][c].items()))
    if cov["open_qa_findings"]:
        print("  Open data-quality findings: " + ", ".join(f"{n} {sev}" for sev, n in sorted(cov["open_qa_findings"].items())))
    for w in warnings:
        print(f"  [yellow]Warning[/yellow] {w}")
    print("Open the app with /wbb-scout:wbb-dashboard, or ask Claude about the data.")


commands = [setup]
