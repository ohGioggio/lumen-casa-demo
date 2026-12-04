"""Event loop compatibile con psycopg async anche su Windows.

Su Windows uvicorn usa ProactorEventLoop, che psycopg (usato da LangGraph per
checkpoint e memoria) non supporta. Avvia uvicorn con:

    uvicorn app.main:app --loop app.loop:loop_factory
"""
import asyncio


def loop_factory() -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop()
