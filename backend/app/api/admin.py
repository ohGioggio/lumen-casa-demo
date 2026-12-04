"""API della dashboard admin. Tutto il router richiede ruolo admin: un user riceve 403.

Nessun endpoint restituisce il testo originale dei clienti: solo versioni redatte,
etichette e metriche. Nessun endpoint restituisce le API key dei provider.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.analytics_agent import build_analytics_agent
from app.agents.memory import delete_memories, list_memory_items, user_from_namespace
from app.config import get_settings
from app.db.models import Conversation, Event, Message
from app.db.session import get_session
from app.kb.factory import get_kb, get_kb_admin
from app.llm.providers import ProviderCreate, ProviderOut, ProviderUpdate, provider_service
from app.observability import analytics
from app.observability.pii import caller_hash, pseudonym, redact
from app.security.auth import Principal, require_role
from app.voice import settings as voice_settings
from app.services.runtime import get_runtime

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_role("admin"))])


# ------------------------------------------------------------------ metriche
@router.get("/overview")
async def get_overview(days: int = Query(7, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> dict:
    return await analytics.overview(s, analytics.resolve(days, date_from, date_to))


@router.get("/metrics/daily")
async def get_daily(days: int = Query(30, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> list[dict]:
    return await analytics.daily_volume(s, analytics.resolve(days, date_from, date_to))


@router.get("/metrics/heatmap")
async def get_heatmap(days: int = Query(30, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> list[dict]:
    return await analytics.hourly_heatmap(s, analytics.resolve(days, date_from, date_to))


@router.get("/metrics/topics")
async def get_topics(days: int = Query(30, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> list[dict]:
    return await analytics.topics(s, analytics.resolve(days, date_from, date_to))


@router.get("/metrics/intents")
async def get_intents(days: int = Query(7, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> list[dict]:
    return await analytics.top_intents(s, analytics.resolve(days, date_from, date_to))


@router.get("/metrics/latency")
async def get_latency(days: int = Query(30, ge=1, le=365), date_from: date | None = None, date_to: date | None = None, s: AsyncSession = Depends(get_session)) -> dict:
    return await analytics.latency(s, analytics.resolve(days, date_from, date_to))


# ------------------------------------------------------------------ conversazioni (redatte)
@router.get("/conversations")
async def list_conversations(
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
    channel: str | None = None,
    topic: str | None = None,
    caller: str | None = Query(None, description="Numero del chiamante, in qualsiasi formato"),
    date_from: date | None = None,
    date_to: date | None = None,
    s: AsyncSession = Depends(get_session),
) -> dict:
    q = select(Conversation)
    if channel:
        q = q.where(Conversation.channel == channel)
    if topic:
        q = q.where(Conversation.topic == topic)
    if caller:
        q = q.where(Conversation.caller_hash == caller_hash(caller))
    if date_from:
        p = analytics.resolve(None, date_from, date_to)
        q = q.where(Conversation.started_at >= p.start, Conversation.started_at < p.end)
    total = (await s.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await s.execute(q.order_by(Conversation.started_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {
        "total": total,
        "items": [
            {
                "id": c.id,
                # pseudonimo stabile: l'admin vede che è lo stesso cliente, non chi è
                "customer": pseudonym(c.user_id),
                "channel": c.channel,
                "caller": c.caller_hint,
                "started_at": c.started_at.isoformat(),
                "turns": c.turns,
                "topic": c.topic,
                "intent": c.intent,
                "resolved": c.resolved,
                "redirected_to_site": c.redirected_to_site,
                "groundedness": c.groundedness,
                "sentiment": c.sentiment,
            }
            for c in rows
        ],
    }


@router.get("/conversations/{conversation_id}")
async def conversation_detail(conversation_id: str, s: AsyncSession = Depends(get_session)) -> dict:
    conv = await s.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversazione non trovata")
    msgs = (await s.execute(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at))).scalars().all()
    events = (await s.execute(select(Event).where(Event.conversation_id == conversation_id).order_by(Event.started_at))).scalars().all()
    return {
        "id": conv.id,
        "channel": conv.channel,
        "topic": conv.topic,
        "intent": conv.intent,
        "resolved": conv.resolved,
        "redirected_to_site": conv.redirected_to_site,
        "groundedness": conv.groundedness,
        "messages": [
            {"role": m.role, "content": m.content_redacted, "sources": m.sources, "created_at": m.created_at.isoformat()} for m in msgs
        ],
        "events": [
            {
                "trace_id": e.trace_id,
                "span_id": e.span_id,
                "parent_span_id": e.parent_span_id,
                "kind": e.kind,
                "name": e.name,
                "started_at": e.started_at.isoformat(),
                "duration_ms": e.duration_ms,
                "tokens_in": e.tokens_in,
                "tokens_out": e.tokens_out,
                "status": e.status,
                "attributes": e.attributes,
            }
            for e in events
        ],
    }


# ------------------------------------------------------------------ memorie
@router.get("/memories")
async def memories_overview() -> list[dict]:
    store = get_runtime().store
    out = []
    for ns in await store.alist_namespaces(prefix=("memories",), limit=500):
        user_id = user_from_namespace(ns)
        items = await list_memory_items(store, user_id)
        out.append(
            {
                "user_id": user_id,
                "customer": pseudonym(user_id),
                "count": len(items),
                "facts": [redact(i["fact"]) for i in items],
            }
        )
    return sorted(out, key=lambda r: r["count"], reverse=True)


@router.delete("/memories/{user_id}")
async def delete_user_memories(user_id: str) -> dict:
    return {"deleted": await delete_memories(get_runtime().store, user_id)}


# ------------------------------------------------------------------ knowledge base (sola lettura)
@router.get("/kb/stats")
async def kb_stats() -> dict:
    stats = await get_kb_admin().stats()
    s = get_settings()
    return {**stats.model_dump(), "adapter": get_kb().name, "embedder": s.kb_embedder, "embedding_model": s.kb_embedding_model}


@router.get("/kb/documents")
async def kb_documents(limit: int = Query(100, le=500), offset: int = 0) -> list[dict]:
    return await get_kb_admin().list_documents(limit, offset)


@router.get("/kb/search")
async def kb_search(q: str = Query(min_length=2), top_k: int = Query(5, le=20)) -> list[dict]:
    """Playground: vedere cosa restituisce l'adapter attivo per una query."""
    return [c.model_dump() for c in await get_kb().search(q, top_k)]


# ------------------------------------------------------------------ provider LLM
@router.get("/llm-providers", response_model=list[ProviderOut])
async def list_providers(s: AsyncSession = Depends(get_session)):
    return await provider_service.list(s)


@router.post("/llm-providers", response_model=ProviderOut, status_code=201)
async def create_provider(body: ProviderCreate, s: AsyncSession = Depends(get_session)):
    return await provider_service.create(s, body)


@router.patch("/llm-providers/{provider_id}", response_model=ProviderOut)
async def update_provider(provider_id: str, body: ProviderUpdate, s: AsyncSession = Depends(get_session)):
    out = await provider_service.update(s, provider_id, body)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Provider non trovato")
    return out


@router.post("/llm-providers/{provider_id}/default", response_model=ProviderOut)
async def make_default(provider_id: str, s: AsyncSession = Depends(get_session)):
    out = await provider_service.set_default(s, provider_id)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Provider non trovato")
    return out


@router.delete("/llm-providers/{provider_id}", status_code=204)
async def delete_provider(provider_id: str, s: AsyncSession = Depends(get_session)):
    try:
        ok = await provider_service.delete(s, provider_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Provider non trovato")


@router.post("/llm-providers/{provider_id}/test")
async def test_provider(provider_id: str, s: AsyncSession = Depends(get_session)) -> dict:
    import time

    model, row = await provider_service.get_chat_model(s, provider_id)
    t0 = time.perf_counter()
    try:
        reply = await model.ainvoke("Rispondi solo con: ok")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": redact(str(exc))[:300]}
    return {"ok": True, "latency_ms": round((time.perf_counter() - t0) * 1000), "reply": str(reply.content)[:100], "model": row.model}


# ------------------------------------------------------------------ analytics agent
class AnalyticsQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.post("/analytics/ask")
async def ask_analytics(body: AnalyticsQuestion, s: AsyncSession = Depends(get_session), p: Principal = Depends(require_role("admin"))) -> dict:
    model, _ = await provider_service.get_chat_model(s)
    agent = build_analytics_agent(model, get_settings().company_name)
    result = await agent.ainvoke({"messages": [{"role": "user", "content": body.question}]}, {"recursion_limit": 25})
    msg = result["messages"][-1]
    tools_used = [m.name for m in result["messages"] if m.type == "tool"]
    content = msg.content if isinstance(msg.content, str) else "".join(b.get("text", "") for b in msg.content if isinstance(b, dict))
    return {"answer": content, "tools_used": tools_used}


# ------------------------------------------------------------------ voce (STT/TTS)
class PreviewRequest(BaseModel):
    text: str = Field(default="Buongiorno, sono l'assistente virtuale di Lumen Casa. Come posso aiutarla?", max_length=300)
    voice_id: str | None = None
    model: str | None = None


@router.get("/voice-settings", response_model=voice_settings.VoiceSettingsOut)
async def get_voice_settings(s: AsyncSession = Depends(get_session)):
    return voice_settings.VoiceSettingsOut.from_row(await voice_settings.get_row(s))


@router.patch("/voice-settings", response_model=voice_settings.VoiceSettingsOut)
async def patch_voice_settings(body: voice_settings.VoiceSettingsUpdate, s: AsyncSession = Depends(get_session)):
    try:
        return await voice_settings.update(s, body)
    except ValueError as exc:
        await s.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.get("/voice-settings/elevenlabs/voices")
async def elevenlabs_voices(s: AsyncSession = Depends(get_session)) -> list[dict]:
    try:
        return await voice_settings.list_voices(s)
    except voice_settings.ElevenLabsError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@router.post("/voice-settings/elevenlabs/preview")
async def elevenlabs_preview(body: PreviewRequest, s: AsyncSession = Depends(get_session)) -> dict:
    try:
        return await voice_settings.synthesize_preview(s, body.text, body.voice_id, body.model)
    except voice_settings.ElevenLabsError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
