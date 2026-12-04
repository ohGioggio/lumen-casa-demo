"""Modello finto, deterministico e gratuito.

Serve a far girare TUTTA la pipeline (deep agent, sottoagente KB, tool, structured
output, classificatore, eventi) senza un vero LLM: utile per test, CI e demo offline.
Non "capisce" nulla: segue regole sui tool che ha a disposizione.
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterator, Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

TOPIC_KEYWORDS = {
    "spedizioni": ["spedizion", "consegna", "corriere", "tracking", "pacco", "arriva"],
    "resi e rimborsi": ["reso", "resi", "rimbors", "restitu", "recesso"],
    "pagamenti": ["pagament", "paypal", "carta", "rate", "fattura", "bonifico"],
    "garanzia e assistenza tecnica": ["garanzia", "guasto", "rotto", "non funziona", "difett", "riparazion"],
    "prodotti": ["lampad", "lampadin", "prodott", "smart", "led", "sensore", "compatib"],
    "app e installazione": ["app", "install", "wi-fi", "wifi", "bluetooth", "collega", "alexa", "google home"],
    "account e ordini": ["account", "password", "ordine", "login", "accesso", "modific"],
    "orari e contatti": ["orari", "telefono", "contatt", "negozio", "showroom", "aperto"],
}


def _text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif isinstance(block, str):
            parts.append(block)
    return "".join(parts)


def guess_topic(text: str) -> str:
    low = text.lower()
    best, best_hits = "altro", 0
    for topic, words in TOPIC_KEYWORDS.items():
        hits = sum(1 for w in words if w in low)
        if hits > best_hits:
            best, best_hits = topic, hits
    return best


def _first_sentences(text: str, n: int = 2) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(sentences[:n]).strip()


class MockChatModel(BaseChatModel):
    model_name: str = "mock-offline"
    min_confidence: float = 0.35
    bound_tools: list[dict] = []
    tool_choice: Any = None

    @property
    def _llm_type(self) -> str:
        return "mock"

    def bind_tools(self, tools: Sequence[Any], *, tool_choice: Any = None, **kwargs: Any):  # type: ignore[override]
        converted = [convert_to_openai_tool(t) for t in tools]
        return self.model_copy(update={"bound_tools": converted, "tool_choice": tool_choice})

    # ------------------------------------------------------------------ core logic
    def _tool_names(self) -> list[str]:
        return [t["function"]["name"] for t in self.bound_tools]

    def _decide(self, messages: list[BaseMessage]) -> AIMessage:
        names = self._tool_names()
        last = messages[-1] if messages else HumanMessage("")
        humans = [m for m in messages if isinstance(m, HumanMessage)]
        last_human = _text(humans[-1]) if humans else ""
        forced = self._forced_tool()

        if forced == "ConversationLabel" or (forced is None and "ConversationLabel" in names and len(names) == 1):
            return self._call("ConversationLabel", self._label(messages))
        if forced == "ScopeVerdict":
            return self._call("ScopeVerdict", self._scope(last_human))
        if forced == "MemoryExtraction" or (forced is None and names == ["MemoryExtraction"]):
            return self._call("MemoryExtraction", {"facts": self._facts(last_human)})

        # Sottoagente KB: cerca, poi risponde con KBAnswer
        if "search_knowledge_base" in names:
            # solo i tool del turno corrente (dopo l'ultimo messaggio umano)
            idx = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
            searches = [m for m in messages[idx + 1 :] if isinstance(m, ToolMessage) and m.name == "search_knowledge_base"]
            if not searches:
                query = last_human
                return self._call("search_knowledge_base", {"query": query, "top_k": 4})
            if "KBAnswer" in names:
                return self._call("KBAnswer", self._kb_answer(_text(searches[-1])))
            # agente vocale: risponde direttamente dai risultati
            return AIMessage(content=self._reply_from_kb(json.dumps(self._kb_answer(_text(searches[-1]))), voice=True))

        # Agente testuale (deep agent): delega al sottoagente via task()
        if "task" in names:
            if isinstance(last, ToolMessage) and last.name == "task":
                return AIMessage(content=self._reply_from_kb(_text(last), voice=False))
            if isinstance(last, HumanMessage):
                return self._call(
                    "task", {"description": last_human, "subagent_type": "kb_researcher"}
                )

        # Agente analytics: un tool di overview, poi un riassunto
        if "get_overview" in names:
            if isinstance(last, ToolMessage):
                return AIMessage(content=self._analytics_summary(_text(last)))
            low = last_human.lower()
            m = re.search(r"(\d+)\s*giorn", low)
            days = 1 if "oggi" in low else int(m.group(1)) if m else 7
            return self._call("get_overview", {"days": days})

        return AIMessage(content=f"[mock] Ho ricevuto: {last_human[:200]}")

    def _forced_tool(self) -> str | None:
        tc = self.tool_choice
        if isinstance(tc, str) and tc not in ("auto", "none", "any", "required"):
            return tc
        if isinstance(tc, dict):
            return tc.get("function", {}).get("name") or tc.get("name")
        if tc in ("any", "required") and len(self.bound_tools) == 1:
            return self._tool_names()[0]
        return None

    @staticmethod
    def _call(name: str, args: dict) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[{"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}", "type": "tool_call"}],
        )

    def _kb_answer(self, raw: str) -> dict:
        try:
            chunks = json.loads(raw).get("results", [])
        except (json.JSONDecodeError, AttributeError):
            chunks = []
        if not chunks:
            return {
                "answer": "Non ho trovato informazioni su questo nella knowledge base.",
                "sources": [],
                "confidence": 0.0,
                "should_redirect_to_site": True,
            }
        top = chunks[0]
        confidence = round(float(top.get("score", 0.0)), 3)
        return {
            "answer": _first_sentences(top.get("content", ""), 2),
            "sources": [{"title": c["title"], "url": c["source_url"]} for c in chunks[:3]],
            "confidence": confidence,
            "should_redirect_to_site": confidence < self.min_confidence,
        }

    @staticmethod
    def _reply_from_kb(raw: str, voice: bool) -> str:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return raw[:600]
        answer = data.get("answer", "")
        sources = data.get("sources") or []
        if data.get("should_redirect_to_site") or not answer:
            site = sources[0]["url"] if sources else "il nostro sito"
            return f"Su questo non ho informazioni sicure. Trovi tutti i dettagli qui: {site}"
        if voice:
            return answer
        if sources:
            return f"{answer}\n\nPer maggiori dettagli: {sources[0]['url']}"
        return answer

    @staticmethod
    def _analytics_summary(raw: str) -> str:
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            return raw[:800]
        topics = ", ".join(f"{t['topic']} ({t['count']})" for t in d.get("top_topics", [])[:3]) or "nessuno"
        ch = d.get("by_channel", {})
        channels = ", ".join(f"{n} {k}" for k, n in sorted(ch.items(), key=lambda x: -x[1])) or "nessuna"
        return (
            f"**Periodo: {d.get('period', '')}**\n\n"
            f"- Conversazioni: {d.get('conversations', 0)} ({channels})\n"
            f"- Risolte {d.get('resolved_pct', 0)}%, rimandate al sito {d.get('redirected_pct', 0)}%, "
            f"fuori tema bloccate {d.get('blocked_off_topic', 0)}\n"
            f"- Temi più chiesti: {topics}\n"
            f"- Latenza media per turno: {d.get('avg_turn_ms', 0)} ms"
        )

    @staticmethod
    def _label(messages: list[BaseMessage]) -> dict:
        text = " ".join(_text(m) for m in messages if isinstance(m, HumanMessage))
        text = text.split("CONVERSAZIONE:", 1)[-1]
        customer = " ".join(l for l in text.splitlines() if l.startswith("CLIENTE")) or text
        low = text.lower()
        redirected = "trovi tutti i dettagli qui" in low or "non ho informazioni" in low
        return {
            "topic": guess_topic(customer),
            "intent": "richiesta informazioni",
            "resolved": not redirected,
            "redirected_to_site": redirected,
            "groundedness": 0.4 if redirected else 0.85,
            "sentiment": "negativo" if any(w in low for w in ("arrabbiat", "pessim", "vergogn")) else "neutro",
        }

    @staticmethod
    def _scope(text: str) -> dict:
        low = text.split("MESSAGGIO DEL CLIENTE:", 1)[-1].lower()
        if guess_topic(low) != "altro":
            return {"category": "in_scope", "reason": "tema aziendale"}
        if any(w in low for w in ("ciao", "buongiorno", "salve", "grazie", "mi chiamo", "perfetto", "ok")):
            return {"category": "small_talk", "reason": "saluto o conferma"}
        return {"category": "off_topic", "reason": "non riguarda l'azienda"}

    @staticmethod
    def _facts(text: str) -> list[str]:
        facts = []
        m = re.search(r"(?i:mi chiamo) ([A-ZÀ-Ü][\wà-ü]+)", text)
        if m:
            facts.append(f"Il cliente si chiama {m.group(1)}")
        m = re.search(r"(?:preferisco|vorrei sempre) ([^.?!]+)", text, re.IGNORECASE)
        if m:
            facts.append(f"Preferenza: {m.group(1).strip()}")
        return facts

    # ------------------------------------------------------------------ langchain plumbing
    def _generate(self, messages: list[BaseMessage], stop=None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs) -> ChatResult:
        msg = self._decide(messages)
        n_in = sum(len(_text(m).split()) for m in messages)
        n_out = len(_text(msg).split()) + 10 * len(msg.tool_calls)
        msg.usage_metadata = {"input_tokens": n_in, "output_tokens": n_out, "total_tokens": n_in + n_out}
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _stream(self, messages: list[BaseMessage], stop=None, run_manager: CallbackManagerForLLMRun | None = None, **kwargs) -> Iterator[ChatGenerationChunk]:
        result = self._generate(messages, stop=stop, **kwargs)
        msg: AIMessage = result.generations[0].message  # type: ignore[assignment]
        if msg.tool_calls:
            chunk = AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {"name": tc["name"], "args": json.dumps(tc["args"]), "id": tc["id"], "index": i, "type": "tool_call_chunk"}
                    for i, tc in enumerate(msg.tool_calls)
                ],
                usage_metadata=msg.usage_metadata,
            )
            yield ChatGenerationChunk(message=chunk)
            return
        words = re.findall(r"\S+\s*", _text(msg))
        for i, word in enumerate(words):
            chunk = AIMessageChunk(content=word, usage_metadata=msg.usage_metadata if i == len(words) - 1 else None)
            if run_manager:
                run_manager.on_llm_new_token(word, chunk=ChatGenerationChunk(message=chunk))
            yield ChatGenerationChunk(message=chunk)
