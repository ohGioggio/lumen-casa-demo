"""Adapter KB su Postgres (DB separato, con pgvector).

Schema atteso (lo crea la pipeline del sito, qui simulata da scripts/seed_kb.py):
  documents(id, title, url, category, content, bytes, updated_at)
  chunks(id, document_id, ord, title, content, tsv tsvector, embedding vector(N))
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.ports import Chunk, EmbedderPort, KBStats, SearchFilters
from app.kb.embedders import vector_literal

_CATEGORY_CLAUSE = "AND (CAST(:category AS text) IS NULL OR d.category = :category)"


def _row_to_chunk(row, retriever: str, score: float) -> Chunk:
    return Chunk(
        chunk_id=row.id,
        document_id=row.document_id,
        title=row.title,
        content=row.content,
        source_url=row.url,
        category=row.category,
        score=max(0.0, min(1.0, float(score))),
        retriever=retriever,
    )


class PostgresKeywordKB:
    """Full-text search di Postgres con dizionario italiano (stemming incluso)."""

    name = "keyword"

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def search(self, query: str, top_k: int = 5, filters: SearchFilters | None = None) -> list[Chunk]:
        # plainto_tsquery mette AND tra i termini: per domande in linguaggio naturale
        # lo trasformiamo in OR e lasciamo che il ranking premi chi ne contiene di più.
        sql = text(
            f"""
            WITH q AS (
              SELECT to_tsquery('italian', replace(plainto_tsquery('italian', :q)::text, '&', '|')) AS tsq
            )
            SELECT c.id, c.document_id, c.title, c.content, d.url, d.category,
                   ts_rank_cd(c.tsv, q.tsq, 32) AS rank
            FROM chunks c JOIN documents d ON d.id = c.document_id, q
            WHERE q.tsq IS NOT NULL AND c.tsv @@ q.tsq {_CATEGORY_CLAUSE}
            ORDER BY rank DESC
            LIMIT :k
            """
        )
        params = {"q": query, "k": top_k, "category": filters.category if filters else None}
        async with self.engine.connect() as conn:
            rows = (await conn.execute(sql, params)).all()
        if not rows:
            return []
        # ts_rank_cd(...,32) è già in 0..1 ma molto compresso: lo riscaliamo sul migliore
        best = max(r.rank for r in rows) or 1.0
        return [_row_to_chunk(r, self.name, 0.3 + 0.6 * (r.rank / best)) for r in rows]


class PgVectorSemanticKB:
    """Ricerca vettoriale con pgvector (distanza coseno)."""

    name = "semantic"

    def __init__(self, engine: AsyncEngine, embedder: EmbedderPort) -> None:
        self.engine = engine
        self.embedder = embedder

    async def search(self, query: str, top_k: int = 5, filters: SearchFilters | None = None) -> list[Chunk]:
        vec = vector_literal(await self.embedder.embed_query(query))
        sql = text(
            f"""
            SELECT c.id, c.document_id, c.title, c.content, d.url, d.category,
                   1 - (c.embedding <=> CAST(:v AS vector)) AS similarity
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE c.embedding IS NOT NULL {_CATEGORY_CLAUSE}
            ORDER BY c.embedding <=> CAST(:v AS vector)
            LIMIT :k
            """
        )
        params = {"v": vec, "k": top_k, "category": filters.category if filters else None}
        async with self.engine.connect() as conn:
            rows = (await conn.execute(sql, params)).all()
        return [_row_to_chunk(r, self.name, r.similarity) for r in rows]


class PostgresKBAdmin:
    """Statistiche in sola lettura per la dashboard (KnowledgeBaseAdminPort)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def stats(self) -> KBStats:
        async with self.engine.connect() as conn:
            docs = (await conn.execute(text("SELECT count(*), coalesce(sum(bytes),0), max(updated_at) FROM documents"))).one()
            chunks = (await conn.execute(text("SELECT count(*) FROM chunks"))).scalar_one()
            sizes = (
                await conn.execute(
                    text(
                        "SELECT coalesce(sum(pg_total_relation_size(c.oid)),0) AS total, "
                        "coalesce(sum(pg_indexes_size(c.oid)),0) AS idx "
                        "FROM pg_class c WHERE c.relname IN ('documents','chunks')"
                    )
                )
            ).one()
            cats = (await conn.execute(text("SELECT coalesce(category,'altro'), count(*) FROM documents GROUP BY 1 ORDER BY 2 DESC"))).all()
        return KBStats(
            documents=docs[0],
            chunks=chunks,
            total_bytes=int(sizes.total),
            index_bytes=int(sizes.idx),
            categories={c: n for c, n in cats},
            last_updated=docs[2].isoformat() if docs[2] else None,
        )

    async def list_documents(self, limit: int = 100, offset: int = 0) -> list[dict]:
        sql = text(
            """
            SELECT d.id, d.title, d.url, d.category, d.bytes, d.updated_at, count(c.id) AS chunks
            FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
            GROUP BY d.id ORDER BY d.title LIMIT :limit OFFSET :offset
            """
        )
        async with self.engine.connect() as conn:
            rows = (await conn.execute(sql, {"limit": limit, "offset": offset})).mappings().all()
        return [{**r, "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None} for r in rows]
