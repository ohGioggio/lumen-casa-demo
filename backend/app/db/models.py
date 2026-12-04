"""Tabelle del Postgres applicativo.

La memoria e i checkpoint di LangGraph stanno nello stesso DB ma nelle tabelle
create da PostgresStore / AsyncPostgresSaver (setup() al bootstrap).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class LLMProvider(Base):
    """Provider LLM gestiti dalla dashboard admin.

    La API key è cifrata (Fernet) e write-only: nessuno schema di risposta la contiene.
    """

    __tablename__ = "llm_providers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(32))  # openai_compatible | mock
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    model: Mapped[str] = mapped_column(String(200))
    api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_key_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    temperature: Mapped[float] = mapped_column(Float, default=0.2)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(100), index=True)
    channel: Mapped[str] = mapped_column(String(20), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    # Etichette del classificatore (aggregabili, niente testo grezzo)
    topic: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    intent: Mapped[str | None] = mapped_column(String(120), nullable=True)
    resolved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    redirected_to_site: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    groundedness: Mapped[float | None] = mapped_column(Float, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # numero del chiamante: salvato solo come HMAC (per cercarlo) + ultime cifre (per mostrarlo)
    caller_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    caller_hint: Mapped[str | None] = mapped_column(String(16), nullable=True)

    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    """Due versioni del testo: raw (visibile SOLO al proprietario) e redatta (per l'admin)."""

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    content_redacted: Mapped[str] = mapped_column(Text)
    sources: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class Event(Base):
    """Osservabilità custom: uno span per step (forma simile a OpenTelemetry)."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trace_id: Mapped[str] = mapped_column(String(32), index=True)  # un turno
    span_id: Mapped[str] = mapped_column(String(64))
    parent_span_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    conversation_id: Mapped[str] = mapped_column(String(32), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))  # turn | llm | tool | retrieval | classifier
    name: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_ms: Mapped[float] = mapped_column(Float)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="ok")
    attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)


Index("ix_events_kind_started", Event.kind, Event.started_at)


class VoiceSettings(Base):
    """Configurazione del canale voce (una riga sola, id="default"), gestita dalla dashboard.

    Come per i provider LLM, la API key ElevenLabs è cifrata e write-only.
    """

    __tablename__ = "voice_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    stt_provider: Mapped[str] = mapped_column(String(32), default="whisper")  # whisper | elevenlabs
    tts_provider: Mapped[str] = mapped_column(String(32), default="kokoro")  # kokoro | elevenlabs
    whisper_model: Mapped[str] = mapped_column(String(64), default="small")
    kokoro_voice: Mapped[str] = mapped_column(String(64), default="if_sara")
    elevenlabs_api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    elevenlabs_api_key_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    elevenlabs_voice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    elevenlabs_voice_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    elevenlabs_tts_model: Mapped[str] = mapped_column(String(64), default="eleven_flash_v2_5")
    elevenlabs_stt_model: Mapped[str] = mapped_column(String(64), default="scribe_v2_realtime")
    # quanto silenzio aspettare dopo l'ultima frase prima di far lavorare l'agente
    turn_end_delay_ms: Mapped[int] = mapped_column(Integer, default=1000, server_default="1000")
    # motore: "pipecat" (STT + agente + TTS, scelti sopra) | "gpt_live" (OpenAI GPT-Live full-duplex)
    engine: Mapped[str] = mapped_column(String(20), default="pipecat", server_default="pipecat")
    openai_api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    openai_api_key_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    gpt_live_model: Mapped[str] = mapped_column(String(64), default="gpt-live-1.1", server_default="gpt-live-1.1")
    gpt_live_voice: Mapped[str] = mapped_column(String(64), default="marin", server_default="marin")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
