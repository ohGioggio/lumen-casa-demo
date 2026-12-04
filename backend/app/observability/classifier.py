"""Classificatore post-conversazione: trasforma testo in etichette aggregabili."""
from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.schemas import TOPICS, ConversationLabel

PROMPT = f"""Analizzi conversazioni di assistenza clienti per un report aggregato.
Il testo è già anonimizzato. Restituisci solo le etichette richieste.

- topic: uno tra {", ".join(TOPICS)}
- intent: cosa voleva il cliente, 3-8 parole, senza dati personali
- resolved: true se il cliente ha ricevuto una risposta utile alla sua domanda
- redirected_to_site: true se l'assistente lo ha rimandato al sito o al servizio clienti
- groundedness: 0..1, quanto le risposte dell'assistente sono supportate dalle FONTI elencate (1 = tutto supportato, 0 = inventato)
- sentiment: del cliente"""


async def classify(model: BaseChatModel, transcript_redacted: str, sources: list[dict]) -> ConversationLabel:
    labeler = model.with_structured_output(ConversationLabel, method="function_calling")
    src = "\n".join(f"- {s['title']} ({s['url']})" for s in sources) or "nessuna"
    result = await labeler.ainvoke(
        [SystemMessage(PROMPT), HumanMessage(f"FONTI:\n{src}\n\nCONVERSAZIONE:\n{transcript_redacted}")]
    )
    return result  # type: ignore[return-value]
