"""Helpers shared by route modules."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def records(df: pd.DataFrame) -> list[dict]:
    """JSON-safe records (NaN -> None)."""
    rows = df.to_dict("records")
    return [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in rows]


def clean(o):
    """Recursively make numpy / NaN / timestamp values JSON-safe."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if math.isnan(float(o)) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if o is pd.NaT:
        return None
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o
