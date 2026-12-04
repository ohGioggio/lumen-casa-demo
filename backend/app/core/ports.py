"""Porte (interfacce) dell'architettura esagonale.

Ogni cosa intercambiabile è un Protocol. Le implementazioni (adapter) vivono in
app/kb, app/llm, app/channels e si registrano nei rispettivi registry.
Per cambiare tecnologia basta scrivere un nuovo adapter e cambiare la config.
"""
from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


# ---------------------------------------------------------------- Knowledge base
class Chunk(BaseModel):
    """Un pezzo di documento restituito dalla KB."""

    chunk_id: str
    document_id: str
    title: str
    content: str
    source_url: str
    category: str | None = None
    score: float = Field(description="Score normalizzato 0..1, più alto = più rilevante")
    retriever: str = Field(description="Quale adapter l'ha trovato: keyword, semantic, hybrid")


class SearchFilters(BaseModel):
    category: str | None = None


@runtime_checkable
class KnowledgeBasePort(Protocol):
    name: str

    async def search(self, query: str, top_k: int = 5, filters: SearchFilters | None = None) -> list[Chunk]:
        ...


class KBStats(BaseModel):
    documents: int
    chunks: int
    total_bytes: int
    index_bytes: int
    categories: dict[str, int]
    last_updated: str | None


@runtime_checkable
class KnowledgeBaseAdminPort(Protocol):
    """Sola lettura: la KB è gestita dalla pipeline del sito, noi la ispezioniamo."""

    async def stats(self) -> KBStats: ...

    async def list_documents(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]: ...


@runtime_checkable
class EmbedderPort(Protocol):
    name: str
    dim: int

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...


# ---------------------------------------------------------------- Canali
ChannelName = Literal["web", "voice", "terminal", "whatsapp", "sip"]


@dataclass
class ChannelContext:
    """Chi parla, da dove, con che ruolo. Passato agli agenti come runtime context."""

    user_id: str
    role: Literal["user", "admin"]
    channel: ChannelName
    conversation_id: str
    memories: list[str] = field(default_factory=list)


class TurnEvent(BaseModel):
    """Evento in uscita da un turno di conversazione, indipendente dal canale."""

    type: Literal["meta", "token", "tool_start", "sources", "message", "error", "done"]
    data: Any = None


@runtime_checkable
class ConversationPort(Protocol):
    """Quello che i canali chiamano: un turno utente -> stream di eventi."""

    def run_turn(self, ctx: ChannelContext, text: str) -> AsyncIterator[TurnEvent]: ...
