"""Entry point FastAPI.

    uv run uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import importlib.util
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, channels, chat, voice_live
from app.config import get_settings
from app.db.models import Base
from app.db.session import app_engine, dispose_engines, session_factory
from app.llm.providers import provider_service
from app.services.conversation import conversation_service
from app.services.runtime import create_runtime, set_runtime
from app.voice import settings as voice_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

VOICE_AVAILABLE = importlib.util.find_spec("pipecat") is not None

MIGRATIONS = [
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS turn_end_delay_ms integer NOT NULL DEFAULT 1000",
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS engine varchar(20) NOT NULL DEFAULT 'pipecat'",
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS openai_api_key_enc text",
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS openai_api_key_last4 varchar(4)",
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS gpt_live_model varchar(64) NOT NULL DEFAULT 'gpt-live-1.1'",
    "ALTER TABLE voice_settings ADD COLUMN IF NOT EXISTS gpt_live_voice varchar(64) NOT NULL DEFAULT 'marin'",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS caller_hash varchar(64)",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS caller_hint varchar(16)",
    "CREATE INDEX IF NOT EXISTS ix_conversations_caller_hash ON conversations (caller_hash)",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Demo: tabelle create all'avvio. In un progetto vero: Alembic.
    async with app_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # mini-migrazioni per DB creati con versioni precedenti della demo
        for stmt in MIGRATIONS:
            await conn.execute(text(stmt))
    async with session_factory()() as s:
        await provider_service.seed_from_env(s)
    runtime = await create_runtime()
    set_runtime(runtime)
    log.info("Pronto. Voce %s", "attiva" if voice_on() else "disattivata")
    try:
        yield
    finally:
        await voice_live.shutdown()
        await conversation_service.drain()
        if voice_on():
            from app.api import voice

            await voice.shutdown()
        await runtime.close()
        set_runtime(None)
        await dispose_engines()


def voice_on() -> bool:
    return VOICE_AVAILABLE and get_settings().voice_enabled


app = FastAPI(title="Customer Care AI demo", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(chat.me_router)
app.include_router(admin.router)
app.include_router(channels.router)
app.include_router(voice_live.router)
if voice_on():
    from app.api import voice

    app.include_router(voice.router)


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True}


@app.get("/api/capabilities")
async def capabilities() -> dict:
    s = get_settings()
    async with session_factory()() as session:
        v = await voice_settings.get_row(session)
    return {
        # GPT-Live non richiede Pipecat: basta la key OpenAI
        "voice": voice_on() or v.engine == "gpt_live",
        "voice_stack": {"engine": v.engine, "stt": v.stt_provider, "tts": v.tts_provider, "live_model": v.gpt_live_model},
        "company": s.company_name,
        "site": s.company_site,
        "kb_adapter": s.kb_adapter,
    }
