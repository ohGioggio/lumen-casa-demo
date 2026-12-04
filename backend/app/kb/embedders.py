"""Adapter per gli embedding (EmbedderPort).

Devono combaciare con quelli usati dalla pipeline che ha riempito la KB:
stessa famiglia di modello e stessa dimensione.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import re
from collections.abc import Sequence

from app.config import Settings
from app.core.ports import EmbedderPort
from app.core.registry import Registry

EMBEDDERS: Registry[EmbedderPort] = Registry("embedder")

_TOKEN = re.compile(r"[a-zà-ÿ0-9]+", re.IGNORECASE)


@EMBEDDERS.register("hashing")
class HashingEmbedder:
    """Embedding lessicale deterministico: zero download, zero costi.

    Non è semantico: serve per test e demo offline.
    """

    name = "hashing"

    def __init__(self, settings: Settings) -> None:
        self.dim = settings.kb_embedding_dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        tokens = [t.lower() for t in _TOKEN.findall(text)]
        # parole + prefissi di 5 lettere: "spedizione" e "spedizioni" si avvicinano
        features = tokens + [t[:5] for t in tokens if len(t) > 5]
        for feat in features:
            h = int(hashlib.md5(feat.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) % 2 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


@EMBEDDERS.register("fastembed")
class FastEmbedEmbedder:
    """Modelli ONNX locali via fastembed (gratis, CPU). Il modello si scarica al primo uso."""

    name = "fastembed"

    def __init__(self, settings: Settings) -> None:
        from fastembed import TextEmbedding

        self.dim = settings.kb_embedding_dim
        self._model = TextEmbedding(settings.kb_embedding_model)

    async def embed_query(self, text: str) -> list[float]:
        vecs = await asyncio.to_thread(lambda: list(self._model.query_embed(text)))
        return vecs[0].tolist()

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        vecs = await asyncio.to_thread(lambda: list(self._model.embed(list(texts))))
        return [v.tolist() for v in vecs]


@EMBEDDERS.register("openai")
class OpenAICompatibleEmbedder:
    """Qualsiasi endpoint /v1/embeddings OpenAI-compatible."""

    name = "openai"

    def __init__(self, settings: Settings) -> None:
        from langchain_openai import OpenAIEmbeddings

        self.dim = settings.kb_embedding_dim
        self._client = OpenAIEmbeddings(
            model=settings.kb_embedding_model,
            base_url=settings.kb_embedding_base_url or None,
            api_key=settings.kb_embedding_api_key or "not-needed",
            dimensions=settings.kb_embedding_dim,
        )

    async def embed_query(self, text: str) -> list[float]:
        return await self._client.aembed_query(text)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._client.aembed_documents(list(texts))


def vector_literal(vec: Sequence[float]) -> str:
    """Formato testuale pgvector: '[0.1,0.2,...]' (evita di registrare tipi custom)."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
