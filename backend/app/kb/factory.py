"""Registry degli adapter KB. Cambiare KB = registrare una factory e cambiare KB_ADAPTER."""
from __future__ import annotations

from functools import lru_cache

from app.config import Settings, get_settings
from app.core.ports import EmbedderPort, KnowledgeBaseAdminPort, KnowledgeBasePort
from app.core.registry import Registry
from app.db.session import kb_engine
from app.kb.embedders import EMBEDDERS
from app.kb.hybrid import HybridRRFKB
from app.kb.postgres import PgVectorSemanticKB, PostgresKBAdmin, PostgresKeywordKB

KB_ADAPTERS: Registry[KnowledgeBasePort] = Registry("adapter KB")


@lru_cache
def get_embedder() -> EmbedderPort:
    s = get_settings()
    return EMBEDDERS.create(s.kb_embedder, s)


@KB_ADAPTERS.register("keyword")
def _keyword(settings: Settings) -> KnowledgeBasePort:
    return PostgresKeywordKB(kb_engine())


@KB_ADAPTERS.register("semantic")
def _semantic(settings: Settings) -> KnowledgeBasePort:
    return PgVectorSemanticKB(kb_engine(), get_embedder())


@KB_ADAPTERS.register("hybrid")
def _hybrid(settings: Settings) -> KnowledgeBasePort:
    return HybridRRFKB([_keyword(settings), _semantic(settings)])


_kb: KnowledgeBasePort | None = None


def get_kb() -> KnowledgeBasePort:
    global _kb
    if _kb is None:
        s = get_settings()
        _kb = KB_ADAPTERS.create(s.kb_adapter, s)
    return _kb


def get_kb_admin() -> KnowledgeBaseAdminPort:
    return PostgresKBAdmin(kb_engine())


def reset_kb() -> None:
    global _kb
    _kb = None
    get_embedder.cache_clear()
