"""AI Assistant endpoints: model list and a streamed (SSE) chat over the tool registry."""

from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: list[ChatMessage]
    model: str | None = None


@router.get("/models")
def models():
    from app.assistant import list_models

    return list_models()


@router.post("/chat")
def chat(body: ChatIn):
    from app.assistant import chat as run

    def sse():
        for ev in run([m.model_dump() for m in body.messages], body.model):
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
