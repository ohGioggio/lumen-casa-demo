"""ConversationService: implementa ConversationPort, il punto d'ingresso di tutti i canali.

Un turno = messaggio utente -> agente del canale -> stream di TurnEvent.
Dopo il turno (in background): eventi su DB, classificazione, estrazione memoria.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select

from app.agents.channel_agents import AGENTS, CHANNEL_AGENT
from app.agents.memory import extract_and_save, get_memories
from app.agents.schemas import AgentContext
from app.core.ports import ChannelContext, TurnEvent
from app.db.models import Conversation, Message
from app.guardrails import scope
from app.db.session import session_factory
from app.kb.factory import get_kb
from app.llm.providers import provider_service
from app.observability.classifier import classify
from app.observability.pii import caller_hash, caller_hint, redact
from app.observability.recorder import EventCallbackHandler, TurnRecorder
from app.services.runtime import get_runtime

log = logging.getLogger(__name__)


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


class ConversationService:
    def __init__(self) -> None:
        self._agents: dict[tuple, object] = {}
        self._background: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ conversazioni
    async def create_conversation(self, user_id: str, channel: str, caller_number: str | None = None) -> Conversation:
        async with session_factory()() as s:
            conv = Conversation(user_id=user_id, channel=channel)
            if caller_number:
                conv.caller_hash, conv.caller_hint = caller_hash(caller_number), caller_hint(caller_number)
            s.add(conv)
            await s.commit()
            await s.refresh(conv)
            return conv

    async def get_owned(self, conversation_id: str, user_id: str) -> Conversation | None:
        async with session_factory()() as s:
            conv = await s.get(Conversation, conversation_id)
            return conv if conv is not None and conv.user_id == user_id else None

    def _agent_for(self, channel: str, model, provider_key: tuple):
        agent_name = CHANNEL_AGENT[channel]
        key = (agent_name, provider_key)
        if key not in self._agents:
            self._agents[key] = AGENTS.create(agent_name, model, get_kb(), get_runtime().checkpointer)
        return self._agents[key], f"{agent_name}_agent"

    # ------------------------------------------------------------------ turno
    async def run_turn(self, ctx: ChannelContext, text: str) -> AsyncIterator[TurnEvent]:
        runtime = get_runtime()
        async with session_factory()() as s:
            model, row = await provider_service.get_chat_model(s)
        agent, agent_name = self._agent_for(ctx.channel, model, (row.id, row.updated_at))
        ctx.memories = await get_memories(runtime.store, ctx.user_id)

        recorder = TurnRecorder(conversation_id=ctx.conversation_id, channel=ctx.channel)
        config = {
            "configurable": {"thread_id": ctx.conversation_id},
            "callbacks": [EventCallbackHandler(recorder)],
            "metadata": {"user_id": ctx.user_id, "channel": ctx.channel},
            "recursion_limit": 50,
        }
        agent_ctx = AgentContext(
            user_id=ctx.user_id, channel=ctx.channel, conversation_id=ctx.conversation_id, memories=ctx.memories
        )
        yield TurnEvent(type="meta", data={"conversation_id": ctx.conversation_id, "trace_id": recorder.trace_id, "model": row.model})

        # Guardrail di ambito: le domande fuori tema non arrivano all'agente (né alla KB, né al budget)
        t_guard = recorder.elapsed_ms
        verdict, used_llm = await scope.check(model, text, await self._previous_answer(ctx.conversation_id))
        blocked = verdict.category in scope.BLOCKED
        recorder.add_span(
            "guardrail", "scope", recorder.elapsed_ms - t_guard,
            status="blocked" if blocked else "ok", category=verdict.category, reason=verdict.reason, llm=used_llm,
        )
        if blocked:
            answer = scope.refusal(verdict.category)
            yield TurnEvent(type="message", data={"content": answer, "blocked": verdict.category})
            recorder.add_span("turn", agent_name, recorder.elapsed_ms, blocked=verdict.category, answer_chars=len(answer))
            yield TurnEvent(type="done")
            self._spawn(self._after_turn(ctx, text, answer, recorder, model, "ok", blocked=verdict.category))
            return

        streamed: list[str] = []
        tool_signaled = False
        status = "ok"
        try:
            with recorder:
                async for chunk, meta in agent.astream(
                    {"messages": [HumanMessage(text)]}, config, context=agent_ctx, stream_mode="messages"
                ):
                    # solo i token della risposta finale dell'agente di canale,
                    # non quelli dei sottoagenti o delle tool call
                    is_top = getattr(chunk, "type", "") == "AIMessageChunk" and meta.get("lc_agent_name", agent_name) == agent_name
                    tool_chunks = getattr(chunk, "tool_call_chunks", None) if is_top else None
                    if tool_chunks:
                        # l'agente ha deciso di usare un tool: i canali possono dire "un attimo, controllo"
                        name = next((c.get("name") for c in tool_chunks if c.get("name")), None)
                        if name and not tool_signaled:
                            tool_signaled = True
                            yield TurnEvent(type="tool_start", data=name)
                        continue
                    if is_top:
                        piece = _text(chunk.content)
                        if piece:
                            streamed.append(piece)
                            yield TurnEvent(type="token", data=piece)
                state = await agent.aget_state(config)
        except Exception as exc:  # noqa: BLE001
            log.exception("Errore nel turno")
            status = "error"
            yield TurnEvent(type="error", data="Si è verificato un errore. Riprova tra poco.")
            recorder.add_span("turn", agent_name, recorder.elapsed_ms, status="error", error=redact(repr(exc))[:200])
            self._spawn(self._after_turn(ctx, text, None, recorder, model, status))
            yield TurnEvent(type="done")
            return

        final = state.values["messages"][-1]
        answer = _text(final.content) if isinstance(final, AIMessage) else "".join(streamed)
        if recorder.sources:
            yield TurnEvent(type="sources", data=recorder.sources)
        yield TurnEvent(type="message", data={"content": answer})
        recorder.add_span(
            "turn",
            agent_name,
            recorder.elapsed_ms,
            model=row.model,
            provider=row.name,
            memories=len(ctx.memories),
            answer_chars=len(answer),
        )
        yield TurnEvent(type="done")
        self._spawn(self._after_turn(ctx, text, answer, recorder, model, status))

    # ------------------------------------------------------------------ post-turno
    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def drain(self) -> None:
        """Attende i lavori in background (usato da test e shutdown)."""
        while self._background:
            await asyncio.gather(*list(self._background), return_exceptions=True)

    async def _previous_answer(self, conversation_id: str) -> str | None:
        async with session_factory()() as s:
            return (
                await s.execute(
                    select(Message.content_redacted)
                    .where(Message.conversation_id == conversation_id, Message.role == "assistant")
                    .order_by(Message.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()

    async def _after_turn(
        self, ctx: ChannelContext, user_text: str, answer: str | None, recorder: TurnRecorder, model, status: str, blocked: str | None = None
    ) -> None:
        try:
            async with session_factory()() as s:
                conv = await s.get(Conversation, ctx.conversation_id)
                if conv is None:
                    return
                s.add(Message(conversation_id=conv.id, role="user", content=user_text, content_redacted=redact(user_text)))
                if answer is not None:
                    s.add(
                        Message(
                            conversation_id=conv.id,
                            role="assistant",
                            content=answer,
                            content_redacted=redact(answer),
                            sources=recorder.sources or None,
                        )
                    )
                conv.turns += 1
                conv.last_activity_at = datetime.now(timezone.utc)
                await s.commit()

                if blocked:
                    # niente classificatore né memoria per i messaggi bloccati
                    if conv.topic is None:
                        conv.topic, conv.intent, conv.resolved, conv.redirected_to_site = "altro", f"bloccata: {blocked}", False, False
                        await s.commit()
                else:
                    if answer is not None:
                        await self._label(s, conv, model, recorder)
                    if ctx.channel != "voice":
                        await self._remember(ctx, model, user_text)
                await recorder.flush(s)
        except Exception:  # noqa: BLE001
            log.exception("Errore nel post-turno")

    async def _label(self, s, conv: Conversation, model, recorder: TurnRecorder) -> None:
        msgs = (await s.execute(select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at))).scalars().all()
        transcript = "\n".join(f"{'CLIENTE' if m.role == 'user' else 'ASSISTENTE'}: {m.content_redacted}" for m in msgs[-12:])
        sources = [src for m in msgs if m.sources for src in m.sources]
        rec_t0 = recorder.elapsed_ms
        try:
            label = await classify(model, transcript, sources)
        except Exception as exc:  # noqa: BLE001
            recorder.add_span("classifier", "conversation_label", recorder.elapsed_ms - rec_t0, status="error", error=repr(exc)[:200])
            return
        recorder.add_span("classifier", "conversation_label", recorder.elapsed_ms - rec_t0, topic=label.topic)
        conv.topic = label.topic
        conv.intent = redact(label.intent)
        conv.resolved = label.resolved
        conv.redirected_to_site = label.redirected_to_site
        conv.groundedness = label.groundedness
        conv.sentiment = label.sentiment
        await s.commit()

    async def _remember(self, ctx: ChannelContext, model, user_text: str) -> None:
        rec_t0 = datetime.now(timezone.utc)
        try:
            saved = await extract_and_save(model, get_runtime().store, ctx.user_id, user_text, ctx.memories)
            log.debug("memorie salvate: %s (%s)", saved, rec_t0)
        except Exception:  # noqa: BLE001
            log.warning("Estrazione memoria fallita", exc_info=True)

    # ------------------------------------------------------------------ storico (solo proprietario)
    async def history(self, conversation_id: str) -> list[dict]:
        async with session_factory()() as s:
            rows = (
                await s.execute(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at))
            ).scalars().all()
        return [{"role": m.role, "content": m.content, "sources": m.sources, "created_at": m.created_at.isoformat()} for m in rows]


conversation_service = ConversationService()
