"""Output strutturati (Pydantic) degli agenti."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

TOPICS = (
    "spedizioni",
    "resi e rimborsi",
    "pagamenti",
    "garanzia e assistenza tecnica",
    "prodotti",
    "app e installazione",
    "account e ordini",
    "orari e contatti",
    "altro",
)
Topic = Literal[
    "spedizioni",
    "resi e rimborsi",
    "pagamenti",
    "garanzia e assistenza tecnica",
    "prodotti",
    "app e installazione",
    "account e ordini",
    "orari e contatti",
    "altro",
]


class Source(BaseModel):
    title: str
    url: str


class KBAnswer(BaseModel):
    """Risposta del sottoagente kb_researcher, basata SOLO sulla knowledge base."""

    answer: str = Field(description="Risposta in italiano, basata solo sui documenti trovati. Vuota se non ci sono informazioni.")
    sources: list[Source] = Field(default_factory=list, description="Documenti usati per rispondere")
    confidence: float = Field(ge=0, le=1, description="Quanto i documenti coprono davvero la domanda (0..1)")
    should_redirect_to_site: bool = Field(description="True se la KB non basta e conviene rimandare al sito")


class ConversationLabel(BaseModel):
    """Etichette aggregabili per la dashboard. Niente dati personali."""

    topic: Topic
    intent: str = Field(max_length=120, description="Cosa voleva il cliente, in 3-8 parole, senza dati personali")
    resolved: bool = Field(description="La richiesta ha ricevuto una risposta utile")
    redirected_to_site: bool = Field(description="L'assistente ha rimandato al sito o al servizio clienti")
    groundedness: float = Field(ge=0, le=1, description="Quanto le risposte sono supportate dalle fonti citate")
    sentiment: Literal["positivo", "neutro", "negativo"]


class MemoryExtraction(BaseModel):
    """Fatti utili e duraturi sul cliente, da ricordare nelle prossime chat."""

    facts: list[str] = Field(
        default_factory=list,
        description="Preferenze o fatti stabili (es. 'ha una lampada Aura E27', 'preferisce PayPal'). "
        "Mai dati sensibili, numeri di carta, indirizzi o contatti.",
    )


@dataclass
class AgentContext:
    """Runtime context passato agli agenti (LangGraph context_schema)."""

    user_id: str
    channel: str
    conversation_id: str
    memories: list[str] = field(default_factory=list)
