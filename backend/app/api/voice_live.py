"""Chiamata con GPT-Live: il backend crea la sessione e si attacca al sideband. Sempre montato."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.ports import ChannelContext
from app.db.session import session_factory
from app.security.auth import DEMO_USERS, Principal, require_role
from app.services.conversation import conversation_service
from app.voice import gpt_live
from app.voice import settings as voice_settings

router = APIRouter(prefix="/api/voice/live", tags=["voice"])
_sidebands: set[asyncio.Task] = set()


class Offer(BaseModel):
    sdp: str


@router.post("/session")
async def start_live_session(body: Offer, p: Principal = Depends(require_role("user", "admin"))) -> dict:
    async with session_factory()() as s:
        cfg = await voice_settings.resolve(s)
    if cfg.engine != "gpt_live":
        raise HTTPException(status.HTTP_409_CONFLICT, "Il motore voce attivo non è GPT-Live")
    try:
        live = await gpt_live.create_session(cfg, body.sdp)
    except gpt_live.GptLiveError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    # la chiamata "arriva" dal numero dell'utente demo (con SIP sarebbe il caller ID vero)
    conv = await conversation_service.create_conversation(p.sub, "voice", DEMO_USERS.get(p.sub, {}).get("phone"))
    ctx = ChannelContext(user_id=p.sub, role=p.role, channel="voice", conversation_id=conv.id)
    task = asyncio.create_task(gpt_live.run_sideband(live["session_id"], cfg.openai_api_key or "", ctx))
    _sidebands.add(task)
    task.add_done_callback(_sidebands.discard)
    return {"sdp": live["sdp"], "type": "answer", "conversation_id": conv.id}


async def shutdown() -> None:
    for t in list(_sidebands):
        t.cancel()
