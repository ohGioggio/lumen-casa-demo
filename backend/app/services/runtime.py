"""Risorse condivise create all'avvio: checkpointer e store LangGraph su Postgres."""
from __future__ import annotations

from contextlib import AsyncExitStack
from dataclasses import dataclass, field

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.base import BaseStore
from langgraph.store.postgres.aio import AsyncPostgresStore

from app.config import get_settings


@dataclass
class Runtime:
    checkpointer: BaseCheckpointSaver
    store: BaseStore
    _stack: AsyncExitStack = field(default_factory=AsyncExitStack)

    async def close(self) -> None:
        await self._stack.aclose()


async def create_runtime() -> Runtime:
    url = get_settings().app_database_url
    stack = AsyncExitStack()
    checkpointer = await stack.enter_async_context(AsyncPostgresSaver.from_conn_string(url))
    store = await stack.enter_async_context(AsyncPostgresStore.from_conn_string(url))
    await checkpointer.setup()
    await store.setup()
    return Runtime(checkpointer=checkpointer, store=store, _stack=stack)


_runtime: Runtime | None = None


def set_runtime(rt: Runtime | None) -> None:
    global _runtime
    _runtime = rt


def get_runtime() -> Runtime:
    if _runtime is None:
        raise RuntimeError("Runtime non inizializzato (lifespan non avviato?)")
    return _runtime
