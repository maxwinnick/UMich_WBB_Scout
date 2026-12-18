"""Data Quality page: dataset health, issue triage (accept / ignore / override), per-player confidence."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.util import clean

router = APIRouter(prefix="/api/quality", tags=["quality"])


class StatusIn(BaseModel):
    status: str
    note: str | None = None
    author: str | None = None


class OverrideIn(BaseModel):
    entity_type: str
    entity_id: str
    field: str
    value: str | None = None
    reason: str = ""
    author: str | None = None
    issue_id: str | None = None


@router.get("/summary")
def summary():
    from app.quality import summary as f

    return clean(f())


@router.get("/issues")
def issues(check: str | None = None, severity: str | None = None, status: str | None = "open",
           entity_type: str | None = None, q: str | None = None, limit: int = 200, offset: int = 0):
    from app.quality import list_issues

    return clean(list_issues(check, severity, None if status == "all" else status, entity_type, None, q, limit, offset))


@router.post("/issues/{issue_id}/status")
def issue_status(issue_id: str, body: StatusIn):
    from app.quality import set_status

    try:
        return set_status(issue_id, body.status, body.note, body.author)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except KeyError:
        raise HTTPException(404, "issue not found")


@router.get("/overrides")
def overrides():
    from app.quality import load_overrides

    return clean(load_overrides().to_dict("records"))


@router.post("/overrides")
def override_add(body: OverrideIn):
    from app.quality import add_override

    try:
        return add_override(body.entity_type, body.entity_id, body.field, body.value, body.reason, body.author, body.issue_id)
    except ValueError as e:  # e.g. a malformed staff override; the message says what to enter
        raise HTTPException(400, str(e)) from None


@router.delete("/overrides/{override_id}")
def override_delete(override_id: str):
    from app.quality import delete_override

    delete_override(override_id)
    return {"ok": True}


@router.get("/players/{player_id}")
def player(player_id: str):
    from app.quality import player_quality

    return clean(player_quality(player_id))


@router.post("/run")
def run():
    """Re-run every check (a few seconds; writes qa_issues / qa_confidence)."""
    from app.quality import run_checks

    return clean(run_checks())
