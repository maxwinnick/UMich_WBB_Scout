"""AI Assistant / MCP tool: read-only SQL against the local DuckDB file, for questions the other tools don't cover."""

from __future__ import annotations

import re
import threading

import duckdb

from app.config import get_settings
from app.tools import tool
from app.tools._fmt import table

MAX_ROWS = 500
SHOW_ROWS = 100
TIMEOUT_S = 30.0

FORBIDDEN = {"INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT", "CREATE", "DROP", "ALTER", "TRUNCATE", "ATTACH", "DETACH",
             "COPY", "EXPORT", "IMPORT", "PRAGMA", "INSTALL", "LOAD", "SET", "RESET", "CALL", "USE", "CHECKPOINT",
             "VACUUM", "GRANT", "REVOKE", "BEGIN", "COMMIT", "ROLLBACK", "SECRET"}
# file / network readers: blocked by name too, in case external access were ever re-enabled
FORBIDDEN_FUNCS = re.compile(r"\b(read_\w+|glob|sniff_csv|parquet_\w+|getenv|query_table|query)\s*\(", re.IGNORECASE)


class SQLRejected(ValueError):
    pass


def _strip(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)


def check_sql(sql: str) -> str:
    """Return the cleaned single SELECT/WITH statement or raise SQLRejected."""
    s = _strip(sql).strip().rstrip(";").strip()
    if not s:
        raise SQLRejected("Empty query.")
    if re.search(r"\b(FROM|JOIN)\s+['\"][^'\"]*\.(csv|parquet|json|db|duckdb|txt)", s, re.IGNORECASE):
        raise SQLRejected("Reading files is not allowed; query the tables (see describe_schema).")
    bare = re.sub(r"'(?:[^']|'')*'", "''", s)  # drop string literals before keyword checks
    if ";" in bare:
        raise SQLRejected("Only one statement is allowed.")
    first = re.match(r"\s*\(?\s*(\w+)", bare)
    if not first or first.group(1).upper() not in ("SELECT", "WITH", "FROM", "VALUES"):
        raise SQLRejected("Only SELECT / WITH queries are allowed.")
    words = {w.upper() for w in re.findall(r"[A-Za-z_]+", re.sub(r'"[^"]*"', '""', bare))}
    bad = sorted(words & FORBIDDEN)
    if bad:
        raise SQLRejected(f"Not allowed in read-only queries: {', '.join(bad)}.")
    if FORBIDDEN_FUNCS.search(bare):
        raise SQLRejected("File, network and dynamic-query functions are not allowed.")
    return s


def execute(sql: str, limit: int = MAX_ROWS, timeout: float = TIMEOUT_S):
    """Run a checked query on a fresh read-only connection with external access disabled; returns a DataFrame."""
    q = check_sql(sql)
    limit = max(1, min(int(limit), MAX_ROWS))
    path = get_settings().db_path
    con = duckdb.connect(str(path), read_only=True)
    try:
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        result: dict = {}

        def run():
            try:
                result["df"] = con.execute(f"SELECT * FROM ({q}) AS _q LIMIT {limit}").df()
            except Exception as e:  # noqa: BLE001 - re-raised in the caller's thread
                result["err"] = e

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            con.interrupt()
            t.join(5)
            raise TimeoutError(f"Query exceeded {timeout:.0f}s. Add filters (season_id, team) or aggregate first.")
        if "err" in result:
            raise result["err"]
        return result["df"]
    finally:
        con.close()


@tool(read_only=True)
def run_sql(query: str, limit: int = 100) -> str:
    """Run a read-only DuckDB SQL query (SELECT / WITH only) against the local database when no other tool answers the question.
    Call describe_schema first. Results are capped at 500 rows; syn_events is ~8.5M rows, so always filter it.

    Args:
        query: A single SELECT or WITH statement in DuckDB SQL.
        limit: Max rows to return (≤ 500).
    """
    try:
        df = execute(query, limit)
    except SQLRejected as e:
        return f"Rejected: {e}"
    except TimeoutError as e:
        return f"Timeout: {e}"
    except duckdb.Error as e:
        return f"SQL error: {e}"
    rows = df.to_dict("records")
    head = f"{len(rows)} row(s)" + (f" (capped at {limit})" if len(rows) >= limit else "")
    return head + "\n\n" + table(rows, list(df.columns), SHOW_ROWS)
