"""`wbb setup` capabilities: what gets planned, and that a clean exit with no data is not recorded as done."""

import json

import duckdb
import pytest
from typer.testing import CliRunner

from app import capabilities
from app.commands import setup


@pytest.fixture(autouse=True)
def _signed_in(monkeypatch):
    """These tests are about the plan and its bookkeeping, not about being signed in: a build machine has no credentials."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "synergy_client_id", "test-id")
    monkeypatch.setattr(get_settings(), "synergy_client_secret", "test-secret")


def _cmds(steps):
    return [" ".join(s.args[:2]) for s in steps]


def test_default_plan_is_the_previous_core_build_plus_quality_checks():
    steps = setup.plan([2026, 2027])
    assert {s.capability for s in steps} == {"core", "events"}
    assert _cmds(steps)[-1] == "quality check"
    assert not any(c.startswith(("rosters", "coaches", "intl")) for c in _cmds(steps))


def test_each_capability_adds_its_own_steps():
    core = setup.plan([2027], capabilities=["core"])
    assert not any("ingest-events" in c or "ingest-deep" in c for c in _cmds(core))
    every = setup.plan([2026, 2027], capabilities=capabilities.parse("all"))
    for cap in capabilities.CAPABILITIES:
        assert any(s.capability == cap for s in every), cap
    cmds = _cmds(every)
    assert cmds.index("rosters fetch") < cmds.index("coaches load") < cmds.index("quality check")
    assert cmds.index("pathways ingest") < cmds.index("quality check")
    assert cmds.index("intl ingest") < cmds.index("intl model")
    assert "validate" not in cmds and _cmds(setup.plan([2027], validate=True))[-1] == "validate"


def test_parse_orders_validates_and_always_includes_core():
    assert capabilities.parse(None) == ["core", "events"]
    assert capabilities.parse("intl, rosters") == ["core", "rosters", "intl"]
    assert capabilities.parse("all") == list(capabilities.CAPABILITIES)
    with pytest.raises(ValueError, match="Unknown capability roster"):
        capabilities.parse("roster")


def test_resume_keys_ignore_worker_counts_but_quality_checks_rerun_for_new_capabilities():
    fast, slow = setup.plan([2027]), setup.plan([2027], throttled=True)
    assert [s.key for s in fast] == [s.key for s in slow]
    assert setup.plan([2027])[-1].key != setup.plan([2027], capabilities=["core", "events", "intl"])[-1].key


@pytest.fixture
def db(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.db import connect

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(tmp_path / "t.duckdb"))
    monkeypatch.setattr(setup, "STATE", tmp_path / "setup_state.json")
    monkeypatch.setattr(setup, "COVERAGE", tmp_path / "setup_coverage.json")
    monkeypatch.setattr(setup, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(setup, "_probe_synergy", lambda: None)
    with connect():
        pass
    return tmp_path


def test_every_step_check_is_valid_sql_and_fails_closed_on_an_empty_database(db):
    for step in setup.plan([2026, 2027], capabilities=capabilities.parse("all")):
        ok, note = setup._check(step)
        assert ok == (step.check is None or not step.required), step.label
        assert bool(note) == bool(step.check)


def test_readiness_ignores_demo_rows_and_reports_partial_builds(db):
    state = {r["name"]: r["state"] for r in capabilities.readiness()}
    assert set(state.values()) == {"missing"}
    con = duckdb.connect(str(db / "t.duckdb"))
    con.execute("INSERT INTO syn_player_seasons (player_id, season_id, season_year) VALUES ('demo-1', 's', 2026)")
    con.execute("INSERT INTO official_staff (team_id, season_year, name) VALUES ('t', 2026, 'Coach A')")
    con.close()
    by = {r["name"]: r for r in capabilities.readiness()}
    assert by["core"]["state"] == "missing" and by["rosters"]["state"] == "partial"
    assert by["rosters"]["command"].endswith("--with rosters") and "--with" not in by["core"]["command"]


class _Proc:
    def __init__(self, code=0):
        self.stdout, self.code = iter(["ok\n"]), code

    def wait(self):
        return self.code


def _run(monkeypatch, plan, on_step=lambda args: 0):
    ran = []
    monkeypatch.setattr(setup, "plan", lambda *a, **k: plan)
    monkeypatch.setattr(setup.subprocess, "Popen", lambda cmd, **k: ran.append(cmd[3:]) or _Proc(on_step(cmd[3:])))
    import typer

    app = typer.Typer()
    app.command()(setup.setup)
    return CliRunner().invoke(app, ["--current-only"]), ran


def test_clean_exit_without_rows_is_not_marked_done(db, monkeypatch):
    plan = [setup.Step("A", ["a"]), setup.Step("Recruits", ["b"], check="SELECT count(*) FROM recruits"), setup.Step("C", ["c"])]
    res, ran = _run(monkeypatch, plan)
    assert res.exit_code == 1 and "stored no rows" in res.output
    assert ran == [["a"], ["b"]]  # stopped before C
    done = next(iter(json.loads(setup.STATE.read_text()).values()))
    assert list(done) == ["a"] and not setup.COVERAGE.exists()

    def fill(args):  # second run: the source answers this time
        if args == ["b"]:
            con = duckdb.connect(str(db / "t.duckdb"))
            con.execute("INSERT INTO recruits (source, class_year, name) VALUES ('espn', 2026, 'P')")
            con.close()
        return 0

    res, ran = _run(monkeypatch, plan, fill)
    assert res.exit_code == 0, res.output
    assert ran == [["b"], ["c"]]  # A was resumed past
    cov = json.loads(setup.COVERAGE.read_text())
    assert cov["capabilities"]["core"]["recruits"] == 1 and cov["open_qa_findings"] == {}


def test_optional_empty_step_warns_continues_and_is_retried_next_run(db, monkeypatch):
    plan = [setup.Step("Events", ["e"], check="SELECT count(*) FROM syn_events", required=False), setup.Step("C", ["c"])]
    res, ran = _run(monkeypatch, plan)
    assert res.exit_code == 0 and "Warning" in res.output and ran == [["e"], ["c"]]
    assert list(next(iter(json.loads(setup.STATE.read_text()).values()))) == ["c"]


def test_failed_subprocess_still_stops_setup(db, monkeypatch):
    res, ran = _run(monkeypatch, [setup.Step("A", ["a"]), setup.Step("B", ["b"])], lambda args: 3)
    assert res.exit_code == 3 and ran == [["a"]] and not setup.STATE.exists()


def test_the_old_circuits_capability_name_still_works():
    assert capabilities.parse("circuits") == ["core", "grassroots"]
    assert capabilities.parse("pathways") == ["core", "grassroots", "college", "pro"]


def test_each_optional_dataset_loads_only_its_own_leagues():
    steps = {s.capability: s.args for s in setup.plan([2027], capabilities=capabilities.parse("all")) if s.args[0] == "pathways"}
    assert steps["grassroots"][:4] == ["pathways", "ingest", "--levels", "grassroots,high_school"]
    assert steps["college"][3] == "juco,college" and steps["pro"][3] == "club,pro"
