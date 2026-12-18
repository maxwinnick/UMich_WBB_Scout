"""Example tool module (also useful on its own): data freshness and table sizes."""

from __future__ import annotations

from app.db import query_df
from app.tools import tool


@tool(read_only=True)
def data_status() -> dict:
    """Row counts per table and the last time each data source was ingested."""
    tables = query_df("SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1")["table_name"]
    counts = {t: int(query_df(f'SELECT count(*) AS n FROM "{t}"')["n"].iloc[0]) for t in tables}
    meta = dict(query_df("SELECT key, value FROM meta").values.tolist())
    return {"tables": counts, "last_ingest": {k: v for k, v in meta.items() if "ingest" in k}}
