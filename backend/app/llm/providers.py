"""Provider LLM: adapter (OpenAI-compatible, mock) + servizio di gestione.

I provider vivono nella tabella llm_providers. Il .env serve solo da seed al primo avvio.
Per aggiungere un nuovo tipo di provider: registra una factory in PROVIDER_KINDS.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.registry import Registry
from app.db.models import LLMProvider
from app.llm.mock import MockChatModel
from app.security.crypto import decrypt_secret, encrypt_secret, last4

log = logging.getLogger(__name__)

ProviderKind = Literal["openai_compatible", "mock"]
PROVIDER_KINDS: Registry[BaseChatModel] = Registry("provider LLM")


@PROVIDER_KINDS.register("openai_compatible")
def _openai_compatible(row: LLMProvider, api_key: str | None) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=row.model,
        base_url=row.base_url or None,
        # Molti endpoint locali (Ollama, LM Studio) accettano qualsiasi key
        api_key=api_key or "not-needed",
        temperature=row.temperature,
        stream_usage=True,
        timeout=60,
        max_retries=1,
    )


@PROVIDER_KINDS.register("mock")
def _mock(row: LLMProvider, api_key: str | None) -> BaseChatModel:
    return MockChatModel(min_confidence=get_settings().kb_min_confidence)


# ------------------------------------------------------------------ schemi API
class ProviderOut(BaseModel):
    """Quello che esce dalle API. NON contiene la key: solo le ultime 4 cifre."""

    id: str
    name: str
    kind: ProviderKind
    base_url: str | None
    model: str
    temperature: float
    is_default: bool
    enabled: bool
    has_api_key: bool
    api_key_hint: str | None = Field(description="Es. '•••• 1a2b'")
    updated_at: datetime

    @classmethod
    def from_row(cls, row: LLMProvider) -> "ProviderOut":
        return cls(
            id=row.id,
            name=row.name,
            kind=row.kind,  # type: ignore[arg-type]
            base_url=row.base_url,
            model=row.model,
            temperature=row.temperature,
            is_default=row.is_default,
            enabled=row.enabled,
            has_api_key=row.api_key_enc is not None,
            api_key_hint=f"•••• {row.api_key_last4}" if row.api_key_last4 else None,
            updated_at=row.updated_at,
        )


class ProviderCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    kind: ProviderKind = "openai_compatible"
    base_url: HttpUrl | None = None
    model: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, description="Write-only: non viene mai restituita")
    temperature: float = Field(default=0.2, ge=0, le=2)
    is_default: bool = False


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    base_url: HttpUrl | None = None
    model: str | None = None
    api_key: str | None = Field(default=None, description="Write-only. Stringa vuota = rimuovi la key")
    temperature: float | None = Field(default=None, ge=0, le=2)
    enabled: bool | None = None


# ------------------------------------------------------------------ servizio
class LLMProviderService:
    def __init__(self) -> None:
        self._cache: dict[tuple[str, datetime], BaseChatModel] = {}

    async def seed_from_env(self, session: AsyncSession) -> None:
        existing = (await session.execute(select(LLMProvider.id).limit(1))).first()
        if existing:
            return
        s = get_settings()
        session.add(LLMProvider(name="Mock offline", kind="mock", model="mock-offline", is_default=not s.llm_model))
        if s.llm_model:
            session.add(
                LLMProvider(
                    name="Provider da .env",
                    kind="openai_compatible",
                    base_url=s.llm_base_url or None,
                    model=s.llm_model,
                    api_key_enc=encrypt_secret(s.llm_api_key) if s.llm_api_key else None,
                    api_key_last4=last4(s.llm_api_key) if s.llm_api_key else None,
                    is_default=True,
                )
            )
        await session.commit()
        log.info("Provider LLM inizializzati dal .env")

    async def list(self, session: AsyncSession) -> list[ProviderOut]:
        rows = (await session.execute(select(LLMProvider).order_by(LLMProvider.created_at))).scalars()
        return [ProviderOut.from_row(r) for r in rows]

    async def create(self, session: AsyncSession, data: ProviderCreate) -> ProviderOut:
        row = LLMProvider(
            name=data.name,
            kind=data.kind,
            base_url=str(data.base_url) if data.base_url else None,
            model=data.model,
            temperature=data.temperature,
        )
        if data.api_key:
            row.api_key_enc = encrypt_secret(data.api_key)
            row.api_key_last4 = last4(data.api_key)
        session.add(row)
        await session.flush()
        if data.is_default:
            await self._make_default(session, row.id)
        await session.commit()
        await session.refresh(row)
        return ProviderOut.from_row(row)

    async def update(self, session: AsyncSession, provider_id: str, data: ProviderUpdate) -> ProviderOut | None:
        row = await session.get(LLMProvider, provider_id)
        if row is None:
            return None
        patch = data.model_dump(exclude_unset=True)
        if "api_key" in patch:
            key = patch.pop("api_key")
            row.api_key_enc = encrypt_secret(key) if key else None
            row.api_key_last4 = last4(key) if key else None
        if "base_url" in patch:
            patch["base_url"] = str(patch["base_url"]) if patch["base_url"] else None
        for field, value in patch.items():
            setattr(row, field, value)
        await session.commit()
        await session.refresh(row)
        return ProviderOut.from_row(row)

    async def delete(self, session: AsyncSession, provider_id: str) -> bool:
        row = await session.get(LLMProvider, provider_id)
        if row is None:
            return False
        if row.is_default:
            raise ValueError("Non puoi eliminare il provider di default: prima impostane un altro")
        await session.delete(row)
        await session.commit()
        return True

    async def set_default(self, session: AsyncSession, provider_id: str) -> ProviderOut | None:
        row = await session.get(LLMProvider, provider_id)
        if row is None:
            return None
        await self._make_default(session, provider_id)
        await session.commit()
        await session.refresh(row)
        return ProviderOut.from_row(row)

    async def _make_default(self, session: AsyncSession, provider_id: str) -> None:
        await session.execute(update(LLMProvider).values(is_default=False))
        await session.execute(update(LLMProvider).where(LLMProvider.id == provider_id).values(is_default=True, enabled=True))

    async def get_row(self, session: AsyncSession, provider_id: str | None = None) -> LLMProvider:
        if provider_id:
            row = await session.get(LLMProvider, provider_id)
        else:
            row = (
                await session.execute(select(LLMProvider).where(LLMProvider.is_default.is_(True), LLMProvider.enabled.is_(True)))
            ).scalar_one_or_none()
        if row is None:
            raise RuntimeError("Nessun provider LLM di default configurato")
        return row

    def build(self, row: LLMProvider) -> BaseChatModel:
        key = (row.id, row.updated_at)
        if key not in self._cache:
            api_key = decrypt_secret(row.api_key_enc) if row.api_key_enc else None
            self._cache[key] = PROVIDER_KINDS.create(row.kind, row, api_key)
        return self._cache[key]

    async def get_chat_model(self, session: AsyncSession, provider_id: str | None = None) -> tuple[BaseChatModel, LLMProvider]:
        row = await self.get_row(session, provider_id)
        return self.build(row), row


provider_service = LLMProviderService()
