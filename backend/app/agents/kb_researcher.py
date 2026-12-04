"""Sottoagente condiviso: l'unico che parla con la knowledge base.

Gli agenti di canale (testo, voce, ...) non vedono la KB: delegano a lui e
ricevono un KBAnswer strutturato. Così la logica di retrieval vive in un posto solo.
"""
from __future__ import annotations

import json
import time

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import tool

from app.agents.schemas import KBAnswer
from app.config import get_settings
from app.core.ports import KnowledgeBasePort
from app.observability.recorder import current_recorder

NAME = "kb_researcher"
DESCRIPTION = (
    "Cerca nella knowledge base ufficiale di {company} e restituisce una risposta con fonti. "
    "Usalo per QUALSIASI domanda su prodotti, ordini, spedizioni, resi, pagamenti, garanzia, app, contatti."
)

PROMPT = """Sei il ricercatore della knowledge base di {company}.
Il tuo unico compito è trovare nei documenti la risposta alla domanda ricevuta.

Regole:
1. Chiama SEMPRE search_knowledge_base, anche più volte con parole diverse se i primi risultati non bastano.
2. Rispondi SOLO con informazioni presenti nei risultati. Non inventare prezzi, tempi o procedure.
3. Se i risultati non coprono la domanda: answer breve, confidence bassa, should_redirect_to_site=true.
4. confidence: 0.9 se un documento risponde esattamente, 0.5 se risponde in parte, sotto {min_conf} se non risponde.
5. Cita in sources i documenti che hai davvero usato.
6. Scrivi in italiano, in modo chiaro e concreto."""


def make_search_tool(kb: KnowledgeBasePort):
    @tool
    async def search_knowledge_base(query: str, top_k: int = 4) -> str:
        """Cerca nella knowledge base aziendale. Restituisce i passaggi più rilevanti con titolo, URL e score (0..1)."""
        t0 = time.perf_counter()
        chunks = await kb.search(query, top_k=max(1, min(top_k, 8)))
        rec = current_recorder()
        if rec is not None:
            rec.add_span(
                "retrieval",
                kb.name,
                (time.perf_counter() - t0) * 1000,
                query_chars=len(query),
                results=len(chunks),
                top_score=round(chunks[0].score, 3) if chunks else 0.0,
                documents=[c.document_id for c in chunks],
            )
            rec.add_sources([{"title": c.title, "url": c.source_url, "score": round(c.score, 3)} for c in chunks[:3]])
        payload = {
            "results": [
                {"title": c.title, "source_url": c.source_url, "score": round(c.score, 3), "content": c.content}
                for c in chunks
            ]
        }
        return json.dumps(payload, ensure_ascii=False)

    return search_knowledge_base


def _prompt() -> str:
    s = get_settings()
    return PROMPT.format(company=s.company_name, min_conf=s.kb_min_confidence)


def subagent_spec(kb: KnowledgeBasePort) -> dict:
    """Specifica per create_deep_agent(subagents=[...]): output strutturato KBAnswer."""
    return {
        "name": NAME,
        "description": DESCRIPTION.format(company=get_settings().company_name),
        "system_prompt": _prompt(),
        "tools": [make_search_tool(kb)],
        "response_format": ToolStrategy(KBAnswer),
    }


def build_kb_researcher(model: BaseChatModel, kb: KnowledgeBasePort):
    """Stesso sottoagente, compilato da solo: lo usano gli agenti che non sono deep agent (voce)."""
    return create_agent(
        model,
        tools=[make_search_tool(kb)],
        system_prompt=_prompt(),
        response_format=ToolStrategy(KBAnswer),
        name=NAME,
    )
