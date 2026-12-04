"""Canale web (adapter HTTP + SSE) e area personale dell'utente.

Tutto è filtrato sul `sub` del token: un utente vede e scrive solo nelle sue conversazioni.
"""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from app.agents.memory import delete_memories, list_memory_items
from app.core.ports import ChannelContext
from app.db.models import Conversation
from app.db.session import session_factory
from app.security.auth import Principal, require_role
from app.services.conversation import conversation_service
from app.services.runtime import get_runtime

router = APIRouter(prefix="/api/chat", tags=["chat"])
me_router = APIRouter(prefix="/api/me", tags=["me"])

# Chat e area personale: user e admin (l'admin può provare la chat), dati sempre filtrati per utente
any_role = require_role("user", "admin")


class NewConversation(BaseModel):
    channel: Literal["web", "terminal"] = "web"


class UserMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/conversations")
async def create_conversation(body: NewConversation, p: Principal = Depends(any_role)) -> dict:
    conv = await conversation_service.create_conversation(p.sub, body.channel)
    return {"id": conv.id, "channel": conv.channel, "started_at": conv.started_at.isoformat()}


@router.get("/conversations")
async def my_conversations(p: Principal = Depends(any_role)) -> list[dict]:
    async with session_factory()() as s:
        rows = (
            await s.execute(
                select(Conversation).where(Conversation.user_id == p.sub).order_by(Conversation.last_activity_at.desc()).limit(50)
            )
        ).scalars()
        return [
            {"id": c.id, "channel": c.channel, "started_at": c.started_at.isoformat(), "turns": c.turns, "topic": c.topic}
            for c in rows
        ]


@router.get("/conversations/{conversation_id}/messages")
async def my_messages(conversation_id: str, p: Principal = Depends(any_role)) -> list[dict]:
    if await conversation_service.get_owned(conversation_id, p.sub) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversazione non trovata")
    return await conversation_service.history(conversation_id)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(conversation_id: str, body: UserMessage, p: Principal = Depends(any_role)):
    conv = await conversation_service.get_owned(conversation_id, p.sub)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversazione non trovata")
    ctx = ChannelContext(user_id=p.sub, role=p.role, channel=conv.channel, conversation_id=conv.id)  # type: ignore[arg-type]

    async def stream():
        async for ev in conversation_service.run_turn(ctx, body.text):
            yield {"event": ev.type, "data": json.dumps(ev.data, ensure_ascii=False)}

    return EventSourceResponse(stream(), ping=15)


@me_router.get("/memories")
async def my_memories(p: Principal = Depends(any_role)) -> list[dict]:
    """Trasparenza: l'utente vede cosa ricorda l'assistente di lui."""
    return await list_memory_items(get_runtime().store, p.sub)


@me_router.delete("/memories")
async def forget_me(p: Principal = Depends(any_role)) -> dict:
    return {"deleted": await delete_memories(get_runtime().store, p.sub)}
