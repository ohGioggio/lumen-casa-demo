"""Query aggregate per la dashboard admin e per l'analytics agent.

Lavorano SOLO su etichette e metriche: nessuna query restituisce testo dei messaggi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

TZ = "Europe/Rome"
ROME = ZoneInfo(TZ)


@dataclass(frozen=True)
class Period:
    """Intervallo [start, end) in UTC. I giorni sono di calendario, fuso Europe/Rome."""

    start: datetime
    end: datetime
    label: str

    @property
    def days(self) -> int:
        return max(1, round((self.end - self.start).total_seconds() / 86400))


def last_days(days: int) -> Period:
    """'Ultimi N giorni' = oggi + i N-1 giorni precedenti, da mezzanotte. Esattamente N, niente arrotondamenti."""
    days = max(1, min(days, 365))
    today = datetime.now(ROME).date()
    start = datetime.combine(today - timedelta(days=days - 1), time.min, ROME)
    label = "oggi" if days == 1 else f"ultimi {days} giorni ({start.date():%d/%m} - {today:%d/%m})"
    return Period(start.astimezone(timezone.utc), datetime.now(timezone.utc), label)


def date_range(date_from: date, date_to: date | None = None) -> Period:
    """Dal giorno X al giorno Y inclusi (fuso Europe/Rome)."""
    date_to = date_to or datetime.now(ROME).date()
    if date_to < date_from:
        date_from, date_to = date_to, date_from
    start = datetime.combine(date_from, time.min, ROME)
    end = datetime.combine(date_to + timedelta(days=1), time.min, ROME)
    return Period(start.astimezone(timezone.utc), end.astimezone(timezone.utc), f"dal {date_from:%d/%m/%Y} al {date_to:%d/%m/%Y}")


def resolve(days: int | None = None, date_from: str | date | None = None, date_to: str | date | None = None) -> Period:
    if date_from:
        df = date.fromisoformat(date_from) if isinstance(date_from, str) else date_from
        dt = (date.fromisoformat(date_to) if isinstance(date_to, str) else date_to) if date_to else None
        return date_range(df, dt)
    return last_days(days or 7)


def _p(period: Period | int) -> Period:
    return period if isinstance(period, Period) else last_days(period)


async def overview(session: AsyncSession, days: Period | int = 7) -> dict:
    p = _p(days)
    row = (
        await session.execute(
            text(
                """
                SELECT count(*) AS conversations,
                       coalesce(sum(turns),0) AS turns,
                       count(DISTINCT user_id) AS users,
                       round(100.0 * avg(CASE WHEN resolved THEN 1 ELSE 0 END) FILTER (WHERE resolved IS NOT NULL), 1) AS resolved_pct,
                       round(100.0 * avg(CASE WHEN redirected_to_site THEN 1 ELSE 0 END) FILTER (WHERE redirected_to_site IS NOT NULL), 1) AS redirected_pct,
                       round(avg(groundedness)::numeric, 2) AS avg_groundedness
                FROM conversations WHERE started_at >= :since AND started_at < :until
                """
            ),
            {"since": p.start, "until": p.end},
        )
    ).mappings().one()
    by_channel = dict(
        (await session.execute(text("SELECT channel, count(*) FROM conversations WHERE started_at >= :since AND started_at < :until GROUP BY 1"), {"since": p.start, "until": p.end})).all()
    )
    lat = (
        await session.execute(
            text(
                """
                SELECT round(avg(duration_ms)) AS avg_ms,
                       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)::numeric) AS p95_ms
                FROM events WHERE kind = 'turn' AND started_at >= :since AND started_at < :until
                """
            ),
            {"since": p.start, "until": p.end},
        )
    ).mappings().one()
    blocked = (
        await session.execute(
            text("SELECT count(*) FROM events WHERE kind='guardrail' AND status='blocked' AND started_at >= :since AND started_at < :until"),
            {"since": p.start, "until": p.end},
        )
    ).scalar_one()
    tokens = (
        await session.execute(
            text("SELECT coalesce(sum(tokens_in),0) AS tin, coalesce(sum(tokens_out),0) AS tout FROM events WHERE kind='llm' AND started_at >= :since AND started_at < :until"),
            {"since": p.start, "until": p.end},
        )
    ).mappings().one()
    return {
        "days": p.days,
        "period": p.label,
        "conversations": row["conversations"],
        "turns": int(row["turns"]),
        "users": row["users"],
        "by_channel": by_channel,
        "resolved_pct": float(row["resolved_pct"] or 0),
        "redirected_pct": float(row["redirected_pct"] or 0),
        "avg_groundedness": float(row["avg_groundedness"] or 0),
        "avg_turn_ms": int(lat["avg_ms"] or 0),
        "p95_turn_ms": int(lat["p95_ms"] or 0),
        "blocked_off_topic": int(blocked),
        "tokens_in": int(tokens["tin"]),
        "tokens_out": int(tokens["tout"]),
        "top_topics": await topics(session, p, limit=5),
    }


async def daily_volume(session: AsyncSession, days: Period | int = 30) -> list[dict]:
    rows = await session.execute(
        text(
            f"""
            SELECT to_char(date_trunc('day', started_at AT TIME ZONE '{TZ}'), 'YYYY-MM-DD') AS day,
                   count(*) FILTER (WHERE channel = 'voice') AS voice,
                   count(*) FILTER (WHERE channel <> 'voice') AS chat,
                   count(*) FILTER (WHERE resolved) AS resolved
            FROM conversations WHERE started_at >= :since AND started_at < :until GROUP BY 1 ORDER BY 1
            """
        ),
        {"since": _p(days).start, "until": _p(days).end},
    )
    return [dict(r) for r in rows.mappings()]


async def hourly_heatmap(session: AsyncSession, days: Period | int = 30) -> list[dict]:
    """Conversazioni per giorno della settimana (1=lun) e ora, fuso Europe/Rome."""
    rows = await session.execute(
        text(
            f"""
            SELECT extract(isodow FROM started_at AT TIME ZONE '{TZ}')::int AS dow,
                   extract(hour FROM started_at AT TIME ZONE '{TZ}')::int AS hour,
                   count(*) AS count
            FROM conversations WHERE started_at >= :since AND started_at < :until GROUP BY 1, 2
            """
        ),
        {"since": _p(days).start, "until": _p(days).end},
    )
    return [dict(r) for r in rows.mappings()]


async def topics(session: AsyncSession, days: Period | int = 30, limit: int = 10) -> list[dict]:
    rows = await session.execute(
        text(
            """
            SELECT topic, count(*) AS count,
                   round(100.0 * avg(CASE WHEN resolved THEN 1 ELSE 0 END), 1) AS resolved_pct,
                   round(100.0 * avg(CASE WHEN redirected_to_site THEN 1 ELSE 0 END), 1) AS redirected_pct
            FROM conversations WHERE started_at >= :since AND started_at < :until AND topic IS NOT NULL
            GROUP BY topic ORDER BY count DESC LIMIT :limit
            """
        ),
        {"since": _p(days).start, "until": _p(days).end, "limit": limit},
    )
    return [{**r, "resolved_pct": float(r["resolved_pct"]), "redirected_pct": float(r["redirected_pct"])} for r in rows.mappings()]


async def top_intents(session: AsyncSession, days: Period | int = 7, limit: int = 10) -> list[dict]:
    rows = await session.execute(
        text(
            """
            SELECT topic, intent, count(*) AS count FROM conversations
            WHERE started_at >= :since AND started_at < :until AND intent IS NOT NULL
            GROUP BY topic, intent ORDER BY count DESC LIMIT :limit
            """
        ),
        {"since": _p(days).start, "until": _p(days).end, "limit": limit},
    )
    return [dict(r) for r in rows.mappings()]


async def latency(session: AsyncSession, days: Period | int = 30) -> dict:
    daily = await session.execute(
        text(
            f"""
            SELECT to_char(date_trunc('day', started_at AT TIME ZONE '{TZ}'), 'YYYY-MM-DD') AS day, channel,
                   round(percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms)::numeric) AS p50,
                   round(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)::numeric) AS p95
            FROM events WHERE kind = 'turn' AND started_at >= :since AND started_at < :until GROUP BY 1, 2 ORDER BY 1
            """
        ),
        {"since": _p(days).start, "until": _p(days).end},
    )
    by_step = await session.execute(
        text(
            """
            SELECT kind, name, count(*) AS calls,
                   round(percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms)::numeric) AS p50,
                   round(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)::numeric) AS p95,
                   count(*) FILTER (WHERE status = 'error') AS errors
            FROM events WHERE started_at >= :since AND started_at < :until AND kind <> 'turn'
            GROUP BY kind, name ORDER BY p95 DESC LIMIT 15
            """
        ),
        {"since": _p(days).start, "until": _p(days).end},
    )
    return {
        "daily": [{**r, "p50": float(r["p50"]), "p95": float(r["p95"])} for r in daily.mappings()],
        "by_step": [{**r, "p50": float(r["p50"]), "p95": float(r["p95"])} for r in by_step.mappings()],
    }


# ------------------------------------------------------------------ singole conversazioni (per l'agente)
OUTCOMES = {
    "risolta": "resolved IS TRUE AND coalesce(redirected_to_site, false) IS FALSE",
    "rimandata_al_sito": "redirected_to_site IS TRUE",
    "non_risolta": "resolved IS FALSE AND coalesce(redirected_to_site, false) IS FALSE AND coalesce(intent, '') NOT LIKE 'bloccata%'",
    "bloccata": "intent LIKE 'bloccata%'",
}


def _outcome(r) -> str:
    if (r["intent"] or "").startswith("bloccata"):
        return "bloccata (fuori tema)"
    if r["redirected_to_site"]:
        return "rimandata al sito"
    if r["resolved"] is None:
        return "in analisi"
    return "risolta" if r["resolved"] else "non risolta"


async def list_conversations(
    session: AsyncSession,
    period: Period,
    *,
    channel: str | None = None,
    topic: str | None = None,
    outcome: str | None = None,
    caller_hash: str | None = None,
    limit: int = 10,
) -> dict:
    where = ["started_at >= :since", "started_at < :until"]
    params: dict = {"since": period.start, "until": period.end, "limit": max(1, min(limit, 50))}
    if channel:
        where.append("channel = :channel")
        params["channel"] = channel
    if topic:
        where.append("topic = :topic")
        params["topic"] = topic
    if outcome in OUTCOMES:
        where.append(f"({OUTCOMES[outcome]})")
    if caller_hash:
        where.append("caller_hash = :caller")
        params["caller"] = caller_hash
    clause = " AND ".join(where)
    total = (await session.execute(text(f"SELECT count(*) FROM conversations WHERE {clause}"), params)).scalar_one()
    rows = (
        await session.execute(
            text(
                f"""
                SELECT id, channel, started_at, last_activity_at, turns, topic, intent, resolved,
                       redirected_to_site, groundedness, sentiment, caller_hint
                FROM conversations WHERE {clause} ORDER BY started_at DESC LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()
    return {
        "period": period.label,
        "total": total,
        "items": [
            {
                "id": r["id"],
                "quando": r["started_at"].astimezone(ROME).strftime("%d/%m/%Y %H:%M"),
                "canale": r["channel"],
                "numero": r["caller_hint"],
                "durata_min": round((r["last_activity_at"] - r["started_at"]).total_seconds() / 60, 1),
                "turni": r["turns"],
                "tema": r["topic"],
                "richiesta": r["intent"],
                "esito": _outcome(r),
                "fondatezza": r["groundedness"],
                "sentiment": r["sentiment"],
            }
            for r in rows
        ],
    }


async def conversation_detail(session: AsyncSession, conversation_id: str) -> dict | None:
    conv = (
        await session.execute(
            text(
                "SELECT id, channel, started_at, turns, topic, intent, resolved, redirected_to_site, groundedness, "
                "sentiment, caller_hint FROM conversations WHERE id = :id"
            ),
            {"id": conversation_id},
        )
    ).mappings().one_or_none()
    if conv is None:
        return None
    msgs = (
        await session.execute(
            text("SELECT role, content_redacted, sources FROM messages WHERE conversation_id = :id ORDER BY created_at"),
            {"id": conversation_id},
        )
    ).mappings().all()
    spans = (
        await session.execute(
            text(
                "SELECT kind, count(*) AS n, round(avg(duration_ms)) AS avg_ms, count(*) FILTER (WHERE status <> 'ok') AS issues "
                "FROM events WHERE conversation_id = :id GROUP BY kind"
            ),
            {"id": conversation_id},
        )
    ).mappings().all()
    return {
        "id": conv["id"],
        "quando": conv["started_at"].astimezone(ROME).strftime("%d/%m/%Y %H:%M"),
        "canale": conv["channel"],
        "numero": conv["caller_hint"],
        "tema": conv["topic"],
        "richiesta": conv["intent"],
        "esito": _outcome(conv),
        "fondatezza": conv["groundedness"],
        "sentiment": conv["sentiment"],
        # testo GIÀ redatto (email, telefoni, IBAN, carte, codici fiscali)
        "trascrizione": [
            {"chi": "cliente" if m["role"] == "user" else "assistente", "testo": m["content_redacted"][:600],
             "fonti": [s_["title"] for s_ in (m["sources"] or [])][:3]}
            for m in msgs[-20:]
        ],
        "step": [{"tipo": s_["kind"], "volte": s_["n"], "media_ms": int(s_["avg_ms"] or 0), "problemi": s_["issues"]} for s_ in spans],
    }
