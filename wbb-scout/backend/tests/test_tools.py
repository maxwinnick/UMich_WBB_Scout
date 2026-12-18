import duckdb
import pytest

from app.tools import load_all
from app.tools.sql import SQLRejected, check_sql, execute

ALLOWED = [
    "SELECT 1",
    "select name from recruits where name = 'Drop Table' limit 3",
    "WITH a AS (SELECT 1 AS x) SELECT * FROM a",
    "SELECT * FROM syn_teams; ",
    "-- comment\nSELECT offset_x FROM t",
    'SELECT "set" FROM t',
    "SELECT replace(name, 'a', 'b') FROM recruits",
]
REJECTED = [
    "DROP TABLE recruits",
    "DELETE FROM recruits",
    "SELECT 1; DROP TABLE recruits",
    "INSERT INTO meta VALUES ('a', 'b')",
    "UPDATE recruits SET rank = 1",
    "ATTACH 'other.db' AS o",
    "COPY recruits TO 'out.csv'",
    "PRAGMA database_list",
    "INSTALL httpfs",
    "LOAD httpfs",
    "SET enable_external_access = true",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM '/tmp/x.parquet'",
    "SELECT getenv('ANTHROPIC_API_KEY')",
    "WITH a AS (SELECT 1) INSERT INTO meta SELECT * FROM a",
    "CREATE TABLE x AS SELECT 1",
    "SELECT * FROM query('DROP TABLE recruits')",
    "/* hi */ CALL pragma_version()",
    "",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_sql_guard_allows_reads(sql):
    assert check_sql(sql)


@pytest.mark.parametrize("sql", REJECTED)
def test_sql_guard_rejects_writes_and_files(sql):
    with pytest.raises(SQLRejected):
        check_sql(sql)


@pytest.fixture
def tiny_db(tmp_path, monkeypatch):
    path = tmp_path / "t.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE nums AS SELECT range AS n FROM range(2000)")
    con.close()
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "wbb_db_path", str(path))
    return path


def test_execute_caps_rows_and_is_read_only(tiny_db):
    assert len(execute("SELECT * FROM nums", limit=10_000)) == 500
    assert len(execute("SELECT * FROM nums", limit=7)) == 7
    with pytest.raises(duckdb.Error):
        execute("SELECT * FROM missing_table")


def test_execute_times_out(tiny_db):
    with pytest.raises(TimeoutError):
        execute("SELECT count(*) FROM range(100000000000) a", timeout=0.5)


def test_tool_schemas_are_valid():
    tools = load_all()
    expected = {"search_players", "get_player", "get_player_court", "get_player_comps", "list_teams", "get_team",
                "get_team_court", "get_team_pipeline", "get_portal_fits", "find_recruits", "overview_findings",
                "geo_summary", "area_detail", "aau_programs", "transfers", "explain_metric", "describe_schema",
                "run_sql", "label_player", "refresh_data", "get_pathways", "project_international_player"}
    assert expected <= set(tools)
    for t in tools.values():
        s = t.input_schema
        assert s["type"] == "object" and set(s["required"]) <= set(s["properties"]), t.name
        assert t.description and len(t.description) < 1024, t.name
        for name, prop in s["properties"].items():
            assert "type" in prop or "anyOf" in prop, (t.name, name)
    assert not tools["label_player"].read_only and not tools["refresh_data"].read_only
    assert tools["run_sql"].read_only
    assert tools["get_player"].input_schema["required"] == ["player_id"]
    assert "description" in tools["get_player"].input_schema["properties"]["season_year"]
    assert tools["geo_summary"].input_schema["properties"]["level"]["enum"][0] == "state"


def test_glossary_includes_core_and_area_terms():
    from app.knowledge import glossary

    g = glossary()
    assert "cis" in g and "value_over_rank" in g
    assert all("title" in t and "short" in t for t in g.values())
