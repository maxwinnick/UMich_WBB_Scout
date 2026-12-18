"""DuckDB storage. One file, columnar, fast for the analytical joins we do."""

from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pandas as pd

from app.config import get_settings

SCHEMA_DIR = Path(__file__).parent / "schema"


def schema_sql() -> str:
    """All schema files in filename order (000_core.sql, 010_..., ...). Each must be idempotent (IF NOT EXISTS)."""
    return "\n".join(f.read_text() for f in sorted(SCHEMA_DIR.glob("*.sql")))




@contextmanager
def connect(read_only: bool = False):
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()  # a read on a blank install creates the file: give it the schema so queries don't fail
    # several ingest processes may run at once: wait for the file lock instead of failing (up to two minutes)
    lock_until = time.monotonic() + 120
    clash_until = time.monotonic() + 30
    while True:
        try:
            con = duckdb.connect(str(path), read_only=read_only and not fresh)
            break
        except duckdb.IOException as e:
            if "lock" not in str(e).lower() or time.monotonic() > lock_until:
                raise
            time.sleep(0.5)
        except (duckdb.ConnectionException, duckdb.BinderException) as e:
            # inside one process DuckDB refuses a writing connection while a read-only one is open (and the reverse):
            # a page that saves while its other requests are still reading. They last milliseconds, so wait them out.
            clash = ("different configuration", "file handle conflict", "already attached")
            if not any(c in str(e).lower() for c in clash) or time.monotonic() > clash_until:
                raise
            time.sleep(0.05)
    try:
        if not read_only or fresh:
            con.execute(schema_sql())
        yield con
    finally:
        con.close()


def upsert_df(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame, append: bool = False) -> int:
    """Insert-or-replace a dataframe whose columns are a subset of the table's.

    `append=True` for tables without a primary key (plain INSERT)."""
    if df.empty:
        return 0
    con.register("_incoming", df)
    cols = ", ".join(df.columns)
    verb = "INSERT" if append else "INSERT OR REPLACE"
    con.execute(f"{verb} INTO {table} ({cols}) SELECT {cols} FROM _incoming")
    con.unregister("_incoming")
    return len(df)


def set_meta(con, key: str, value: str) -> None:
    con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", [key, value])


def query_df(sql: str, params: list | None = None) -> pd.DataFrame:
    """Read-only, so the API never holds the write lock an ingest needs."""
    with connect(read_only=True) as con:
        return con.execute(sql, params or []).df()
