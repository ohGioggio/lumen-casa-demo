"""Genera traffico SINTETICO degli ultimi N giorni, così la dashboard admin non è vuota.

    uv run python -m scripts.seed_demo_traffic --days 30 --per-day 40
    uv run python -m scripts.seed_demo_traffic --wipe     # cancella solo i dati sintetici

I clienti sintetici hanno user_id "sintetico-NN": il traffico reale della demo resta separato.
"""
from __future__ import annotations

import argparse
import asyncio
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from zoneinfo import ZoneInfo

from app.db.models import Base, Conversation, Event, Message, new_id
from app.observability.pii import caller_hash, caller_hint
from app.db.session import app_engine, dispose_engines, session_factory

ROME = ZoneInfo("Europe/Rome")

# tema -> (peso, domande tipo, % risolte, % rimandate)
TOPICS = {
    "spedizioni": (24, ["Quanto costa la spedizione express?", "In quanti giorni arriva in Sardegna?", "Il corriere non mi ha trovato, cosa faccio?"], 0.9, 0.08),
    "resi e rimborsi": (18, ["Come faccio un reso?", "Quando arriva il rimborso su PayPal?", "Posso rendere una lampadina aperta?"], 0.85, 0.12),
    "app e installazione": (16, ["La lampadina non si collega al Wi-Fi", "Come collego Alexa?", "Funziona con la rete a 5 GHz?"], 0.7, 0.25),
    "prodotti": (12, ["Che differenza c'è tra Aura e Studio?", "Il sensore Passo funziona senza hub?", "Avete lampadine GU10 smart?"], 0.8, 0.15),
    "pagamenti": (10, ["Posso pagare a rate?", "Come ottengo la fattura elettronica?", "Accettate Satispay?"], 0.75, 0.2),
    "garanzia e assistenza tecnica": (9, ["La lampada lampeggia, è difettosa?", "Come attivo la garanzia di 3 anni?", "Mi è arrivata rotta"], 0.65, 0.3),
    "account e ordini": (7, ["Ho dimenticato la password", "Posso modificare l'ordine?", "Dov'è il mio ordine 48213?"], 0.6, 0.35),
    "orari e contatti": (4, ["Che orari ha il servizio clienti?", "Avete uno showroom a Roma?", "Qual è il numero di telefono?"], 0.8, 0.2),
}
HOUR_WEIGHTS = [0.2, 0.1, 0.05, 0.05, 0.05, 0.1, 0.3, 0.8, 1.6, 2.6, 3.2, 3.0, 2.2, 1.8, 2.4, 2.9, 2.7, 2.3, 2.0, 2.1, 1.8, 1.2, 0.7, 0.4]
CHANNELS = [("web", 0.62), ("voice", 0.28), ("terminal", 0.10)]


def pick(weighted):
    items, weights = zip(*weighted)
    return random.choices(items, weights=weights, k=1)[0]


async def wipe() -> None:
    async with session_factory()() as s:
        ids = (await s.execute(select(Conversation.id).where(Conversation.user_id.like("sintetico-%")))).scalars().all()
        await s.execute(delete(Event).where(Event.conversation_id.in_(ids)))
        await s.execute(delete(Conversation).where(Conversation.id.in_(ids)))
        await s.commit()
    print(f"Eliminate {len(ids)} conversazioni sintetiche")


async def generate(days: int, per_day: int) -> None:
    async with app_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    random.seed(42)
    topic_weights = [(t, v[0]) for t, v in TOPICS.items()]
    now = datetime.now(ROME)
    total = 0
    async with session_factory()() as s:
        for d in range(days, -1, -1):
            day = (now - timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
            weekend = day.isoweekday() >= 6
            n = int(per_day * (0.55 if weekend else 1.0) * random.uniform(0.75, 1.25) * (1 + 0.01 * (days - d)))
            for _ in range(n):
                hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
                started = day + timedelta(hours=hour, minutes=random.randint(0, 59), seconds=random.randint(0, 59))
                if started > now:
                    continue
                topic = pick(topic_weights)
                _, questions, p_res, p_red = TOPICS[topic]
                channel = pick(CHANNELS)
                redirected = random.random() < p_red
                resolved = (not redirected) and random.random() < p_res + 0.1
                turns = random.choice([1, 1, 1, 2, 2, 3, 4])
                question = random.choice(questions)
                n_user = random.randint(1, 120)
                phone = f"+39 3{n_user % 50 + 20:02d} {100 + n_user:03d} {1000 + n_user * 7:04d}"
                conv = Conversation(
                    id=new_id(),
                    user_id=f"sintetico-{n_user:03d}",
                    caller_hash=caller_hash(phone) if channel == "voice" else None,
                    caller_hint=caller_hint(phone) if channel == "voice" else None,
                    channel=channel,
                    started_at=started.astimezone(timezone.utc),
                    last_activity_at=(started + timedelta(minutes=turns * 1.5)).astimezone(timezone.utc),
                    turns=turns,
                    topic=topic,
                    intent=question.rstrip("?").lower()[:120],
                    resolved=resolved,
                    redirected_to_site=redirected,
                    groundedness=round(random.uniform(0.35, 0.7) if redirected else random.uniform(0.75, 0.98), 2),
                    sentiment=random.choices(["positivo", "neutro", "negativo"], weights=[3, 6, 1 + 3 * (not resolved)])[0],
                )
                s.add(conv)
                s.add(Message(conversation_id=conv.id, role="user", content=question, content_redacted=question, created_at=conv.started_at))
                s.add(
                    Message(
                        conversation_id=conv.id,
                        role="assistant",
                        content="(risposta sintetica)",
                        content_redacted="(risposta sintetica)",
                        created_at=conv.started_at + timedelta(seconds=3),
                    )
                )
                for t in range(turns):
                    _add_turn_spans(s, conv, conv.started_at + timedelta(seconds=40 * t))
                total += 1
            await s.commit()
    print(f"Generate {total} conversazioni sintetiche su {days} giorni")


def _add_turn_spans(s, conv: Conversation, t0: datetime) -> None:
    trace = new_id()
    voice = conv.channel == "voice"
    retrieval = random.lognormvariate(3.3, 0.4)  # ~27 ms
    llm_calls = [random.lognormvariate(6.6 if voice else 6.9, 0.35) for _ in range(3 if voice else 4)]
    total = sum(llm_calls) + retrieval + random.uniform(30, 120)
    spans = [("turn", "voice_agent" if voice else "text_agent", total, None, None)]
    spans += [("llm", "gpt-4o-mini", ms, random.randint(800, 2600), random.randint(20, 220)) for ms in llm_calls]
    spans += [("retrieval", "hybrid", retrieval, None, None), ("tool", "search_knowledge_base", retrieval + 3, None, None)]
    spans += [("tool", "ask_knowledge_base" if voice else "task", sum(llm_calls[1:3]) + retrieval, None, None)]
    spans += [("classifier", "conversation_label", random.lognormvariate(6.4, 0.3), 600, 60)]
    for kind, name, ms, tin, tout in spans:
        s.add(
            Event(
                trace_id=trace,
                span_id=new_id(),
                conversation_id=conv.id,
                channel=conv.channel,
                kind=kind,
                name=name,
                started_at=t0,
                duration_ms=round(ms, 1),
                tokens_in=tin,
                tokens_out=tout,
                status="error" if random.random() < 0.01 else "ok",
                attributes={"synthetic": True},
            )
        )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--per-day", type=int, default=40)
    parser.add_argument("--wipe", action="store_true")
    args = parser.parse_args()
    if args.wipe:
        await wipe()
    else:
        await generate(args.days, args.per_day)
    await dispose_engines()


if __name__ == "__main__":
    asyncio.run(main())
