"""Adapter di canale non ancora implementati: mostrano dove si collegano.

Un nuovo canale deve solo:
  1. autenticare/identificare l'utente (es. numero WhatsApp -> user_id)
  2. creare o riprendere una conversazione
  3. chiamare conversation_service.run_turn(ctx, testo) e inoltrare gli eventi
"""
from fastapi import APIRouter, HTTPException, Request, status

router = APIRouter(prefix="/api/channels", tags=["channels"])


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(request: Request):
    # Esempio di flusso con WhatsApp Cloud API:
    #   payload = await request.json()
    #   wa_id = payload["entry"][0]["changes"][0]["value"]["contacts"][0]["wa_id"]
    #   ctx = ChannelContext(user_id=f"wa:{wa_id}", role="user", channel="whatsapp", conversation_id=...)
    #   answer = "".join(e.data for e in run_turn(...) if e.type == "token")
    #   -> POST https://graph.facebook.com/v.../messages
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "Adapter WhatsApp non ancora implementato (stub)")


@router.post("/sip/incoming")
async def sip_incoming():
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "Adapter telefonia SIP non ancora implementato (stub)")
