"""What has Synergy added to its External API since we last looked?

Synergy publishes its API as an OpenAPI document. Each run flattens it to a set of names (every endpoint with its query
filters, every data type with its fields), compares that with the copy saved last time, and records what is new or
gone. New fields are how we find data worth loading that the app does not use yet; nothing is downloaded here.
"""

from __future__ import annotations

import json
from datetime import datetime

import httpx

from app.config import get_settings

SPEC_PATH = "/swagger/v1/swagger.json"


def _files():
    d = get_settings().db_path.parent
    return d / "synergy_api_snapshot.json", d / "synergy_api_changes.json"


def flatten(spec: dict) -> set[str]:
    """'GET /api/games ?teamId' and 'PlayerBoxscore.hasStarted' style names for everything the API offers."""
    out: set[str] = set()
    for path, ops in (spec.get("paths") or {}).items():
        for method, op in ops.items():
            if method not in ("get", "post", "put", "delete"):
                continue
            out.add(f"{method.upper()} {path}")
            for prm in op.get("parameters") or []:
                if prm.get("in") == "query":
                    out.add(f"{method.upper()} {path} ?{prm.get('name')}")
    for name, sc in ((spec.get("components") or {}).get("schemas") or {}).items():
        for field in sc.get("properties") or {}:
            if not field.endswith("Url"):                  # playlist links: one per stat, never data
                out.add(f"{name}.{field}")
        for value in sc.get("enum") or []:
            out.add(f"{name}={value}")
    return out


def fetch_spec() -> dict:
    from app.sources.synergy import SynergyClient

    s = get_settings()
    with SynergyClient() as c:
        r = httpx.get(s.synergy_base_url.rstrip("/") + SPEC_PATH, headers={"Authorization": f"Bearer {c._access_token()}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def compare(old: set[str] | None, new: set[str]) -> dict:
    if old is None:
        return {"first_run": True, "added": [], "removed": [], "total": len(new)}
    return {"first_run": False, "added": sorted(new - old), "removed": sorted(old - new), "total": len(new)}


def run(spec: dict | None = None) -> dict:
    """Compare today's API with the saved copy, keep a log of changes, and save today's as the new baseline."""
    snap, log = _files()
    new = flatten(spec if spec is not None else fetch_spec())
    old = set(json.loads(snap.read_text())) if snap.is_file() else None
    result = {**compare(old, new), "checked_at": datetime.now().isoformat(timespec="seconds")}
    history = json.loads(log.read_text()) if log.is_file() else []
    if result["added"] or result["removed"]:
        history.append(result)
    log.write_text(json.dumps(history[-20:], indent=1))
    snap.write_text(json.dumps(sorted(new)))
    return result


def status() -> dict:
    """When the API was last checked and the most recent change found (for the Settings page)."""
    snap, log = _files()
    history = json.loads(log.read_text()) if log.is_file() else []
    checked = datetime.fromtimestamp(snap.stat().st_mtime).isoformat(timespec="seconds") if snap.is_file() else None
    return {"checked_at": checked, "latest_change": history[-1] if history else None}
