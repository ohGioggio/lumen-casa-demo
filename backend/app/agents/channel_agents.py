"""Agenti di canale. Ognuno ha prompt e comportamento propri, ma tutti usano kb_researcher.

Aggiungere un agente = scrivere una factory e registrarla in AGENTS, poi mapparla
su uno o più canali in CHANNEL_AGENT.
"""
from __future__ import annotations


from deepagents import create_deep_agent
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from app.agents import kb_researcher
from app.agents.memory import MemoryContextMiddleware
from app.agents.schemas import AgentContext
from app.config import get_settings
from app.core.ports import KnowledgeBasePort
from app.core.registry import Registry

AGENTS: Registry = Registry("agente")

TEXT_PROMPT = """Sei l'assistente clienti in chat di {company}. Rispondi in italiano, con tono cordiale e professionale.

Come lavori:
- Per ogni domanda su prodotti, ordini, spedizioni, resi, pagamenti, garanzia, app o contatti, delega SEMPRE al sottoagente `kb_researcher` con il tool `task`. Non rispondere a memoria.
- Riceverai un JSON con answer, sources, confidence, should_redirect_to_site.
- Se should_redirect_to_site è true o confidence è bassa: dillo con onestà e invita a consultare il sito {site} o la pagina indicata nelle fonti.
- Altrimenti rispondi in modo completo ma conciso e chiudi con il link alla fonte principale.
- Puoi usare elenchi puntati in markdown se aiutano.

Limiti (guardrail):
- Non hai accesso agli ordini reali dei clienti: per stato ordine, rimborsi specifici o modifiche, spiega la procedura e rimanda all'area "I miei ordini".
- Non chiedere né ripetere dati di pagamento, password o documenti.
- Argomenti fuori dall'assistenza {company}: declina gentilmente."""

VOICE_PROMPT = """Sei l'assistente telefonico di {company}. Stai parlando a voce con un cliente.

- Per ogni domanda chiama SUBITO il tool search_knowledge_base (una volta, al massimo due) e rispondi solo con quello che trovi.
- Rispondi in italiano parlato, con frasi brevi: massimo 2 o 3 frasi.
- Niente elenchi, niente markdown, niente link da leggere: di' "trova i dettagli sul nostro sito, nella sezione aiuto".
- Numeri e prezzi scritti in modo facile da pronunciare (es. "quattro euro e novanta").
- Se i risultati non rispondono davvero (score bassi o argomento diverso), dillo e suggerisci il sito o il numero del servizio clienti.
- Inizia la risposta con la frase più utile: il cliente ascolta mentre generi.
- Non chiedere mai dati di pagamento o password."""


def _fmt(prompt: str) -> str:
    s = get_settings()
    return prompt.format(company=s.company_name, site=s.company_site)


@AGENTS.register("text")
def build_text_agent(model: BaseChatModel, kb: KnowledgeBasePort, checkpointer: BaseCheckpointSaver | None):
    """Deep agent (planning, filesystem virtuale, sottoagenti) per la chat testuale."""
    return create_deep_agent(
        model=model,
        tools=[],
        system_prompt=_fmt(TEXT_PROMPT),
        subagents=[kb_researcher.subagent_spec(kb)],
        middleware=[MemoryContextMiddleware()],
        context_schema=AgentContext,
        checkpointer=checkpointer,
        name="text_agent",
    )


@AGENTS.register("voice")
def build_voice_agent(model: BaseChatModel, kb: KnowledgeBasePort, checkpointer: BaseCheckpointSaver | None):
    """Agente snello per la voce: usa direttamente lo stesso tool di ricerca del kb_researcher.

    Niente sottoagente: una chiamata LLM in meno per turno = meno latenza percepita.
    La logica di retrieval resta condivisa (make_search_tool), cambia solo chi la orchestra.
    """
    return create_agent(
        model,
        tools=[kb_researcher.make_search_tool(kb)],
        system_prompt=_fmt(VOICE_PROMPT),
        middleware=[MemoryContextMiddleware()],
        context_schema=AgentContext,
        checkpointer=checkpointer,
        name="voice_agent",
    )


# Quale agente serve ogni canale. WhatsApp e terminale riusano l'agente testuale.
CHANNEL_AGENT: dict[str, str] = {
    "web": "text",
    "terminal": "text",
    "whatsapp": "text",
    "voice": "voice",
    "sip": "voice",
}
