"""Adapter composito: combina qualsiasi coppia (o più) di KnowledgeBasePort con RRF.

Non sa nulla di Postgres: potresti comporre un Elasticsearch con un Qdrant.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

from app.core.ports import Chunk, KnowledgeBasePort, SearchFilters


log = logging.getLogger(__name__)


class HybridRRFKB:
    name = "hybrid"

    def __init__(self, retrievers: Sequence[KnowledgeBasePort], k: int = 60, fan_out: int = 3) -> None:
        self.retrievers = list(retrievers)
        self.k = k
        self.fan_out = fan_out

    async def search(self, query: str, top_k: int = 5, filters: SearchFilters | None = None) -> list[Chunk]:
        results = await asyncio.gather(
            *(r.search(query, top_k * self.fan_out, filters) for r in self.retrievers), return_exceptions=True
        )
        errors = [r for r in results if isinstance(r, BaseException)]
        for retriever, res in zip(self.retrievers, results):
            if isinstance(res, BaseException):
                log.warning("Retriever %s fallito: %r", retriever.name, res)
        if errors and len(errors) == len(results):
            # se falliscono tutti non è "nessun risultato": è un errore da mostrare
            raise RuntimeError(f"Tutti i retriever della KB sono falliti: {errors[0]!r}") from errors[0]
        fused: dict[str, float] = {}
        best: dict[str, Chunk] = {}
        found_by: dict[str, set[str]] = {}
        for res in results:
            if isinstance(res, BaseException):
                continue  # un retriever giù non deve far fallire la risposta
            for rank, chunk in enumerate(res):
                fused[chunk.chunk_id] = fused.get(chunk.chunk_id, 0.0) + 1.0 / (self.k + rank + 1)
                found_by.setdefault(chunk.chunk_id, set()).add(chunk.retriever)
                if chunk.chunk_id not in best or chunk.score > best[chunk.chunk_id].score:
                    best[chunk.chunk_id] = chunk
        ranked = sorted(fused, key=fused.get, reverse=True)[:top_k]
        out = []
        for cid in ranked:
            c = best[cid]
            # lo score resta interpretabile (0..1); bonus se entrambi i retriever concordano
            agreement = 0.1 if len(found_by[cid]) > 1 else 0.0
            out.append(c.model_copy(update={"retriever": self.name, "score": min(1.0, c.score + agreement)}))
        return out
