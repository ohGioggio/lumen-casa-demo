"""Agente della dashboard admin: recap, metriche e ricerca puntuale di conversazioni.

Esempi: "recap di oggi", "ultimi 4 giorni" (esattamente 4), "dal 1 al 3 dicembre",
"com'è andata l'ultima chiamata?", "chiamate dal numero 347 123 4567".
Tool solo in lettura. I testi che può leggere sono già redatti (niente email, telefoni, IBAN...)
e i numeri di telefono non sono salvati in chiaro: si cercano tramite HMAC e si mostrano come "••• 567".
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import tool

from app.db.session import session_factory
from app.observability import analytics
from app.observability.pii import caller_hash

PROMPT = """Sei l'analista del servizio clienti di {company}. Rispondi all'admin in italiano.
Oggi è {today} (fuso Europe/Rome).

Come scegliere il periodo nei tool (rispettalo ALLA LETTERA, non arrotondare):
- "oggi" -> days=1; "ieri" -> date_from=date_to=data di ieri
- "ultimi N giorni" -> days=N esatto (oggi incluso, da mezzanotte). Esempio: "ultimi 4 giorni" -> days=4, mai 7.
- "settimana scorsa", "dal 1 al 3 dicembre", "a novembre" -> date_from e date_to in formato YYYY-MM-DD
- se non viene detto nulla -> days=7
Nella risposta indica sempre il periodo usato (il campo "period" dei risultati).

Conversazioni singole:
- "ultima chiamata" -> list_conversations(channel="voice", limit=1), poi get_conversation con quell'id
- "ultima chat" -> channel="web"; "ultima conversazione" -> senza canale
- "chiamate dal numero X" -> list_conversations(caller_number="X"); il numero lo vedi solo come "••• 567": non scriverlo mai per intero
- per riassumere una conversazione usa get_conversation e racconta: richiesta, risposta data, esito, problemi

Regole:
- Usa i tool, non inventare numeri. Struttura: 2-3 frasi di sintesi, poi elenco puntato con i dati chiave,
  poi 1-2 osservazioni utili (es. temi con molti rimandi al sito = contenuti mancanti nella knowledge base).
- I testi sono già anonimizzati: non provare a ricostruire dati personali."""


def _dump(data) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _period(days: int | None, date_from: str | None, date_to: str | None) -> analytics.Period:
    return analytics.resolve(days, date_from, date_to)




@tool
async def get_overview(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """KPI del periodo: conversazioni per canale, % risolte e rimandate al sito, fuori tema bloccate, fondatezza, latenze, temi principali.
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        return _dump(await analytics.overview(s, _period(days, date_from, date_to)))


@tool
async def get_daily_volume(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """Conversazioni per giorno, separate tra chat e voce.
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        return _dump(await analytics.daily_volume(s, _period(days, date_from, date_to)))


@tool
async def get_topics(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """Temi più richiesti con % di risolte e di rimandi al sito.
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        return _dump(await analytics.topics(s, _period(days, date_from, date_to)))


@tool
async def get_top_intents(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """Le richieste più frequenti (intento sintetico, anonimo) per tema.
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        return _dump(await analytics.top_intents(s, _period(days, date_from, date_to)))


@tool
async def get_busiest_hours(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """Le 10 combinazioni giorno della settimana (1=lunedì) e ora con più conversazioni.
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        rows = await analytics.hourly_heatmap(s, _period(days, date_from, date_to))
    rows.sort(key=lambda r: r["count"], reverse=True)
    return _dump(rows[:10])


@tool
async def get_latency(days: int | None = None, date_from: str | None = None, date_to: str | None = None) -> str:
    """Latenze p50/p95 per giorno e per step (llm, tool, retrieval, guardrail).
    Periodo: days=N per 'ultimi N giorni' (esatto, oggi incluso), oppure date_from/date_to (YYYY-MM-DD, inclusi)."""
    async with session_factory()() as s:
        return _dump(await analytics.latency(s, _period(days, date_from, date_to)))


@tool
async def list_conversations(
    limit: int = 10,
    channel: Literal["voice", "web", "terminal"] | None = None,
    topic: str | None = None,
    outcome: Literal["risolta", "rimandata_al_sito", "non_risolta", "bloccata"] | None = None,
    caller_number: str | None = None,
    days: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> str:
    """Elenca le conversazioni più recenti con filtri: canale (voice = chiamate), tema, esito, numero del chiamante.
    Restituisce id, data, canale, numero mascherato, durata, tema, richiesta, esito. Per 'l'ultima chiamata' usa channel='voice', limit=1.
    Senza periodo cerca negli ultimi 30 giorni."""
    period = _period(days or (None if date_from else 30), date_from, date_to)
    async with session_factory()() as s:
        return _dump(
            await analytics.list_conversations(
                s, period, channel=channel, topic=topic, outcome=outcome,
                caller_hash=caller_hash(caller_number) if caller_number else None, limit=limit,
            )
        )


@tool
async def get_conversation(conversation_id: str) -> str:
    """Dettaglio di una conversazione (id preso da list_conversations): trascrizione redatta, fonti usate, esito, tempi degli step."""
    async with session_factory()() as s:
        detail = await analytics.conversation_detail(s, conversation_id)
    return _dump(detail or {"errore": "conversazione non trovata"})


TOOLS = [get_overview, get_daily_volume, get_topics, get_top_intents, get_busiest_hours, get_latency, list_conversations, get_conversation]


def build_analytics_agent(model: BaseChatModel, company: str):
    giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    now = datetime.now(analytics.ROME)
    today = f"{giorni[now.weekday()]} {now:%d/%m/%Y}, ore {now:%H:%M}"
    return create_agent(model, tools=TOOLS, system_prompt=PROMPT.format(company=company, today=today), name="analytics_agent")
