"""Memoria a lungo termine per utente (LangGraph Store su Postgres).

- namespace ("memories", user_id): un documento per fatto
- MemoryContextMiddleware aggiunge i fatti al system prompt a ogni chiamata
- extract_and_save() gira dopo il turno e salva solo fatti utili e non sensibili
"""
from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.store.base import BaseStore

from app.agents.schemas import MemoryExtraction
from app.observability.pii import redact


def namespace(user_id: str) -> tuple[str, str]:
    # LangGraph non accetta "." nelle etichette dei namespace
    return ("memories", user_id.replace(".", ":"))


def user_from_namespace(ns: tuple[str, ...]) -> str:
    return ns[1].replace(":", ".")


async def get_memories(store: BaseStore, user_id: str, limit: int = 20) -> list[str]:
    items = await store.asearch(namespace(user_id), limit=limit)
    return [i.value["fact"] for i in items]


async def list_memory_items(store: BaseStore, user_id: str) -> list[dict]:
    items = await store.asearch(namespace(user_id), limit=100)
    return [{"key": i.key, "fact": i.value["fact"], "created_at": i.value.get("created_at")} for i in items]


async def delete_memories(store: BaseStore, user_id: str) -> int:
    items = await store.asearch(namespace(user_id), limit=1000)
    for i in items:
        await store.adelete(namespace(user_id), i.key)
    return len(items)


async def extract_and_save(model: BaseChatModel, store: BaseStore, user_id: str, user_text: str, known: list[str]) -> list[str]:
    extractor = model.with_structured_output(MemoryExtraction, method="function_calling")
    prompt = (
        "Estrai dal messaggio del cliente solo fatti utili e duraturi per future conversazioni di assistenza "
        "(prodotti posseduti, preferenze, problemi ricorrenti). Ignora saluti e domande generiche. "
        "Non salvare MAI dati di contatto, indirizzi, pagamenti o documenti. "
        f"Fatti già noti: {known or 'nessuno'}. Non ripeterli."
    )
    result = await extractor.ainvoke([SystemMessage(prompt), HumanMessage(user_text)])
    facts = [redact(f.strip()) for f in (result.facts if result else []) if f.strip()]
    saved = []
    for fact in facts:
        if fact in known or "[" in fact:  # duplicato o conteneva PII
            continue
        key = hashlib.sha1(fact.lower().encode()).hexdigest()[:16]
        await store.aput(namespace(user_id), key, {"fact": fact, "created_at": datetime.now(timezone.utc).isoformat()})
        saved.append(fact)
    return saved


class MemoryContextMiddleware(AgentMiddleware):
    """Aggiunge in coda al system prompt quello che sappiamo del cliente."""

    def _augment(self, request: ModelRequest) -> ModelRequest:
        ctx = getattr(request.runtime, "context", None)
        memories = getattr(ctx, "memories", None) if ctx is not None else None
        if not memories:
            return request
        note = "\n\nCosa sappiamo di questo cliente (usalo per personalizzare, non ripeterlo a memoria):\n" + "\n".join(
            f"- {m}" for m in memories
        )
        base = request.system_message
        blocks = list(base.content_blocks) if base is not None else []
        blocks.append({"type": "text", "text": note})
        return request.override(system_message=SystemMessage(content=blocks))

    def wrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
        return handler(self._augment(request))

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
    ) -> ModelResponse:
        return await handler(self._augment(request))
