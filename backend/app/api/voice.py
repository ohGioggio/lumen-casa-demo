"""Signaling WebRTC per la chiamata simulata. Montato solo se l'extra "voice" è installato."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.ports import ChannelContext
from app.security.auth import DEMO_USERS, Principal, require_role
from app.services.conversation import conversation_service

router = APIRouter(prefix="/api/voice", tags=["voice"])

_handler = None
_calls: set[asyncio.Task] = set()


def _get_handler():
    global _handler
    if _handler is None:
        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler

        _handler = SmallWebRTCRequestHandler()
    return _handler


class Offer(BaseModel):
    sdp: str
    type: str
    pc_id: str | None = None


@router.post("/offer")
async def offer(body: Offer, p: Principal = Depends(require_role("user", "admin"))) -> dict:
    from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest

    from app.channels.voice import run_call

    # la chiamata "arriva" dal numero dell'utente demo (con SIP sarebbe il caller ID vero)
    conv = await conversation_service.create_conversation(p.sub, "voice", DEMO_USERS.get(p.sub, {}).get("phone"))
    ctx = ChannelContext(user_id=p.sub, role=p.role, channel="voice", conversation_id=conv.id)

    async def on_connection(connection):
        task = asyncio.create_task(run_call(connection, ctx))
        _calls.add(task)
        task.add_done_callback(_calls.discard)

    answer = await _get_handler().handle_web_request(
        SmallWebRTCRequest(sdp=body.sdp, type=body.type, pc_id=body.pc_id), on_connection
    )
    return {**(answer or {}), "conversation_id": conv.id}


async def shutdown() -> None:
    if _handler is not None:
        await _handler.close()
    for t in list(_calls):
        t.cancel()
