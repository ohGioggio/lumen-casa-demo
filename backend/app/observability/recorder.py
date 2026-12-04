"""Osservabilità custom: span per ogni step, salvati nel Postgres applicativo.

- EventCallbackHandler si aggancia ai callback di LangChain/LangGraph (LLM e tool)
- i tool possono aggiungere span espliciti (es. retrieval) via current_recorder()
- a fine turno flush() scrive tutto nella tabella events

Gli span hanno una forma simile a OpenTelemetry (trace_id, span_id, parent): un
exporter verso Langfuse/OTel si può aggiungere senza toccare il resto.
"""
from __future__ import annotations

import contextvars
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.outputs import LLMResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Event, new_id
from app.observability.pii import redact

_current: contextvars.ContextVar["TurnRecorder | None"] = contextvars.ContextVar("turn_recorder", default=None)


def current_recorder() -> "TurnRecorder | None":
    return _current.get()


def _short(value: Any, n: int = 300) -> str:
    s = value if isinstance(value, str) else str(value)
    return redact(s[:n])


@dataclass
class Span:
    span_id: str
    parent_span_id: str | None
    kind: str
    name: str
    started_at: datetime
    duration_ms: float = 0.0
    tokens_in: int | None = None
    tokens_out: int | None = None
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class TurnRecorder:
    conversation_id: str
    channel: str
    trace_id: str = field(default_factory=new_id)
    spans: list[Span] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    kb_answers: list[dict[str, Any]] = field(default_factory=list)
    _t0: float = field(default_factory=time.perf_counter)
    _token: contextvars.Token | None = None

    def __enter__(self) -> "TurnRecorder":
        self._token = _current.set(self)
        return self

    def __exit__(self, *exc) -> None:
        if self._token is not None:
            _current.reset(self._token)

    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._t0) * 1000

    def add_span(self, kind: str, name: str, duration_ms: float, parent: str | None = None, status: str = "ok", **attrs: Any) -> None:
        self.spans.append(
            Span(
                span_id=new_id(),
                parent_span_id=parent,
                kind=kind,
                name=name,
                started_at=datetime.now(timezone.utc) - timedelta(milliseconds=duration_ms),
                duration_ms=round(duration_ms, 1),
                status=status,
                attributes=attrs,
            )
        )

    def add_sources(self, chunks: list[dict[str, Any]]) -> None:
        seen = {s["url"] for s in self.sources}
        for c in chunks:
            if c["url"] not in seen:
                self.sources.append(c)
                seen.add(c["url"])

    async def flush(self, session: AsyncSession) -> None:
        for s in self.spans:
            session.add(
                Event(
                    trace_id=self.trace_id,
                    span_id=s.span_id,
                    parent_span_id=s.parent_span_id,
                    conversation_id=self.conversation_id,
                    channel=self.channel,
                    kind=s.kind,
                    name=s.name,
                    started_at=s.started_at,
                    duration_ms=s.duration_ms,
                    tokens_in=s.tokens_in,
                    tokens_out=s.tokens_out,
                    status=s.status,
                    attributes=s.attributes,
                )
            )
        await session.commit()
        self.spans.clear()


class EventCallbackHandler(AsyncCallbackHandler):
    """Trasforma i callback di LangChain in span del TurnRecorder."""

    def __init__(self, recorder: TurnRecorder) -> None:
        self.recorder = recorder
        self._open: dict[UUID, tuple[float, Span]] = {}

    def _start(self, run_id: UUID, parent_run_id: UUID | None, kind: str, name: str, attrs: dict) -> None:
        span = Span(
            span_id=str(run_id),
            parent_span_id=str(parent_run_id) if parent_run_id else None,
            kind=kind,
            name=name,
            started_at=datetime.now(timezone.utc),
            attributes=attrs,
        )
        self._open[run_id] = (time.perf_counter(), span)

    def _end(self, run_id: UUID, status: str = "ok", **updates: Any) -> Span | None:
        item = self._open.pop(run_id, None)
        if item is None:
            return None
        t0, span = item
        span.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        span.status = status
        for k, v in updates.items():
            setattr(span, k, v)
        self.recorder.spans.append(span)
        return span

    async def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kwargs) -> None:
        meta = metadata or {}
        name = meta.get("ls_model_name") or (serialized or {}).get("name") or "llm"
        self._start(run_id, parent_run_id, "llm", str(name), {"node": meta.get("langgraph_node"), "agent": meta.get("lc_agent_name")})

    async def on_llm_end(self, response: LLMResult, *, run_id, **kwargs) -> None:
        tin = tout = None
        try:
            msg = response.generations[0][0].message  # type: ignore[attr-defined]
            usage = getattr(msg, "usage_metadata", None) or {}
            tin, tout = usage.get("input_tokens"), usage.get("output_tokens")
            calls = [tc["name"] for tc in getattr(msg, "tool_calls", []) or []]
        except (IndexError, AttributeError):
            calls = []
        span = self._end(run_id, tokens_in=tin, tokens_out=tout)
        if span and calls:
            span.attributes["tool_calls"] = calls

    async def on_llm_error(self, error: BaseException, *, run_id, **kwargs) -> None:
        span = self._end(run_id, status="error")
        if span:
            span.attributes["error"] = _short(repr(error), 200)

    async def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, inputs=None, **kwargs) -> None:
        name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
        attrs: dict[str, Any] = {"input": _short(input_str)}
        if name == "task" and isinstance(inputs, dict):
            attrs["subagent"] = inputs.get("subagent_type")
        self._start(run_id, parent_run_id, "tool", name, attrs)

    async def on_tool_end(self, output, *, run_id, **kwargs) -> None:
        span = self._end(run_id)
        if span:
            span.attributes["output_chars"] = len(str(getattr(output, "content", output)))

    async def on_tool_error(self, error: BaseException, *, run_id, **kwargs) -> None:
        span = self._end(run_id, status="error")
        if span:
            span.attributes["error"] = _short(repr(error), 200)
