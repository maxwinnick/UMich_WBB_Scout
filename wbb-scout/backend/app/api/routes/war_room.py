"""GM War Room: saved roster scenarios per team (short write connections; the API otherwise reads only)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.util import clean
from app.db import connect, query_df

router = APIRouter(prefix="/api/war-room", tags=["war-room"])


class ScenarioIn(BaseModel):
    id: str | None = None
    team_id: str
    name: str
    payload: dict


@router.get("/scenarios")
def list_scenarios(team_id: str | None = None):
    sql = "SELECT id, team_id, name, payload_json, updated_at FROM war_room_scenarios"
    df = query_df(sql + (" WHERE team_id = ?" if team_id else "") + " ORDER BY updated_at DESC", [team_id] if team_id else [])
    return clean([{"id": r.id, "team_id": r.team_id, "name": r.name, "payload": json.loads(r.payload_json),
                   "updated_at": str(r.updated_at)} for r in df.itertuples()])


@router.post("/scenarios")
def save_scenario(body: ScenarioIn):
    sid = body.id or uuid.uuid4().hex[:12]
    if not body.name.strip():
        raise HTTPException(400, "name required")
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO war_room_scenarios VALUES (?, ?, ?, ?, ?)",
                    [sid, body.team_id, body.name.strip()[:80], json.dumps(body.payload), datetime.now()])
    return {"id": sid}


@router.delete("/scenarios/{sid}")
def delete_scenario(sid: str):
    with connect() as con:
        con.execute("DELETE FROM war_room_scenarios WHERE id = ?", [sid])
    return {"ok": True}
