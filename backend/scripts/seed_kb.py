"""Simula la pipeline del sito: crea lo schema della KB e la riempie.

In produzione questo lavoro lo fa la pipeline di deployment del sito. Qui serve
solo ad avere una KB già pronta per l'azienda finta "Lumen Casa".

    uv run python -m scripts.seed_kb            # crea/aggiorna
    uv run python -m scripts.seed_kb --reset    # ricrea da zero
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from app.config import get_settings
from app.db.session import dispose_engines, kb_engine
from app.kb.embedders import vector_literal
from app.kb.factory import get_embedder

DATA_DIR = Path(__file__).parent / "kb_data"


def schema_sql(dim: int) -> list[str]:
    return [
        "CREATE EXTENSION IF NOT EXISTS vector",
        """CREATE TABLE IF NOT EXISTS documents (
            id text PRIMARY KEY,
            title text NOT NULL,
            url text NOT NULL,
            category text,
            content text NOT NULL,
            bytes integer NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        )""",
        f"""CREATE TABLE IF NOT EXISTS chunks (
            id text PRIMARY KEY,
            document_id text NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            ord integer NOT NULL,
            title text NOT NULL,
            content text NOT NULL,
            tsv tsvector GENERATED ALWAYS AS (
                setweight(to_tsvector('italian', title), 'A') || setweight(to_tsvector('italian', content), 'B')
            ) STORED,
            embedding vector({dim})
        )""",
        "CREATE INDEX IF NOT EXISTS ix_chunks_tsv ON chunks USING gin (tsv)",
        "CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)",
    ]


def parse_doc(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    _, front, body = raw.split("---", 2)
    meta = dict(line.split(": ", 1) for line in front.strip().splitlines())
    return {"id": path.stem, **meta, "content": body.strip()}


def chunk(text_: str, max_chars: int = 700) -> list[str]:
    """Chunking per paragrafi, accorpando quelli brevi."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text_) if p.strip()]
    out, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > max_chars:
            out.append(cur)
            cur = p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        out.append(cur)
    return out


async def seed(reset: bool = False) -> None:
    settings = get_settings()
    embedder = get_embedder()
    engine = kb_engine()
    docs = [parse_doc(p) for p in sorted(DATA_DIR.glob("*.md"))]

    async with engine.begin() as conn:
        if reset:
            await conn.execute(text("DROP TABLE IF EXISTS chunks, documents CASCADE"))
        for stmt in schema_sql(settings.kb_embedding_dim):
            await conn.execute(text(stmt))

    total_chunks = 0
    for doc in docs:
        pieces = chunk(doc["content"])
        vectors = await embedder.embed_documents([f"{doc['title']}. {p}" for p in pieces])
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": doc["id"]})
            await conn.execute(
                text(
                    "INSERT INTO documents (id, title, url, category, content, bytes, updated_at) "
                    "VALUES (:id, :title, :url, :category, :content, :bytes, :ts)"
                ),
                {**doc, "bytes": len(doc["content"].encode()), "ts": datetime.now(timezone.utc)},
            )
            for i, (piece, vec) in enumerate(zip(pieces, vectors)):
                cid = hashlib.sha1(f"{doc['id']}:{i}".encode()).hexdigest()[:16]
                await conn.execute(
                    text(
                        "INSERT INTO chunks (id, document_id, ord, title, content, embedding) "
                        "VALUES (:id, :doc, :ord, :title, :content, CAST(:emb AS vector))"
                    ),
                    {"id": cid, "doc": doc["id"], "ord": i, "title": doc["title"], "content": piece, "emb": vector_literal(vec)},
                )
        total_chunks += len(pieces)
    print(f"KB pronta: {len(docs)} documenti, {total_chunks} chunk, embedder={embedder.name} ({settings.kb_embedding_dim}d)")
    await dispose_engines()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    asyncio.run(seed(parser.parse_args().reset))
