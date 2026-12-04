"""Impostazioni del canale voce + client ElevenLabs per la dashboard.

Non importa Pipecat: la dashboard funziona anche senza l'extra "voice".
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import VoiceSettings
from app.security.crypto import decrypt_secret, encrypt_secret, last4

ELEVEN_API = "https://api.elevenlabs.io"
Engine = Literal["pipecat", "gpt_live"]
SttProvider = Literal["whisper", "elevenlabs"]
TtsProvider = Literal["kokoro", "elevenlabs"]

# Modelli TTS ElevenLabs utili per una chiamata (tutti multilingua, italiano incluso)
TTS_MODELS = {
    "eleven_flash_v2_5": "Flash v2.5: latenza minima (consigliato per le chiamate)",
    "eleven_turbo_v2_5": "Turbo v2.5: bilanciato",
    "eleven_multilingual_v2": "Multilingual v2: qualità massima, più lento",
}


class VoiceSettingsOut(BaseModel):
    engine: Engine
    openai_has_key: bool
    openai_key_hint: str | None
    gpt_live_model: str
    gpt_live_voice: str
    stt_provider: SttProvider
    tts_provider: TtsProvider
    whisper_model: str
    kokoro_voice: str
    elevenlabs_has_key: bool
    elevenlabs_key_hint: str | None
    elevenlabs_voice_id: str | None
    elevenlabs_voice_name: str | None
    elevenlabs_tts_model: str
    elevenlabs_stt_model: str
    turn_end_delay_ms: int
    tts_models: dict[str, str] = TTS_MODELS
    updated_at: datetime

    @classmethod
    def from_row(cls, r: VoiceSettings) -> "VoiceSettingsOut":
        return cls(
            engine=r.engine,  # type: ignore[arg-type]
            openai_has_key=r.openai_api_key_enc is not None,
            openai_key_hint=f"•••• {r.openai_api_key_last4}" if r.openai_api_key_last4 else None,
            gpt_live_model=r.gpt_live_model,
            gpt_live_voice=r.gpt_live_voice,
            stt_provider=r.stt_provider,  # type: ignore[arg-type]
            tts_provider=r.tts_provider,  # type: ignore[arg-type]
            whisper_model=r.whisper_model,
            kokoro_voice=r.kokoro_voice,
            elevenlabs_has_key=r.elevenlabs_api_key_enc is not None,
            elevenlabs_key_hint=f"•••• {r.elevenlabs_api_key_last4}" if r.elevenlabs_api_key_last4 else None,
            elevenlabs_voice_id=r.elevenlabs_voice_id,
            elevenlabs_voice_name=r.elevenlabs_voice_name,
            elevenlabs_tts_model=r.elevenlabs_tts_model,
            elevenlabs_stt_model=r.elevenlabs_stt_model,
            turn_end_delay_ms=r.turn_end_delay_ms,
            updated_at=r.updated_at,
        )


class VoiceSettingsUpdate(BaseModel):
    engine: Engine | None = None
    openai_api_key: str | None = Field(default=None, description="Write-only. Stringa vuota = rimuovi")
    gpt_live_model: str | None = Field(default=None, max_length=64)
    gpt_live_voice: str | None = Field(default=None, max_length=64)
    stt_provider: SttProvider | None = None
    tts_provider: TtsProvider | None = None
    whisper_model: str | None = None
    kokoro_voice: str | None = None
    elevenlabs_api_key: str | None = Field(default=None, description="Write-only. Stringa vuota = rimuovi")
    elevenlabs_voice_id: str | None = None
    elevenlabs_voice_name: str | None = None
    elevenlabs_tts_model: str | None = None
    turn_end_delay_ms: int | None = Field(default=None, ge=200, le=4000)


@dataclass(frozen=True)
class ResolvedVoiceConfig:
    """Quello che serve alla pipeline per una chiamata (key in chiaro, solo in memoria)."""

    stt_provider: str
    tts_provider: str
    whisper_model: str
    kokoro_voice: str
    elevenlabs_api_key: str | None
    elevenlabs_voice_id: str | None
    elevenlabs_tts_model: str
    elevenlabs_stt_model: str
    turn_end_delay_ms: int
    engine: str = "pipecat"
    openai_api_key: str | None = None
    gpt_live_model: str = "gpt-live-1.1"
    gpt_live_voice: str = "marin"


class ElevenLabsError(RuntimeError):
    pass


def _explain(r: httpx.Response) -> ElevenLabsError:
    try:
        detail = r.json().get("detail")
        msg = detail.get("message") if isinstance(detail, dict) else str(detail)
    except ValueError:
        msg = r.text[:200]
    if r.status_code == 401:
        return ElevenLabsError(
            "ElevenLabs ha rifiutato la key (401). Controlla che sia copiata per intero e che abbia i permessi "
            f"'Voices: read', 'Text to Speech' e 'Speech to Text'. Dettaglio: {msg}"
        )
    return ElevenLabsError(f"ElevenLabs ha risposto {r.status_code}: {msg}")


async def get_row(session: AsyncSession) -> VoiceSettings:
    row = await session.get(VoiceSettings, "default")
    if row is None:
        s = get_settings()
        row = VoiceSettings(id="default", whisper_model=s.voice_stt_model, kokoro_voice=s.voice_tts_voice)
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


async def update(session: AsyncSession, data: VoiceSettingsUpdate) -> VoiceSettingsOut:
    row = await get_row(session)
    patch = data.model_dump(exclude_unset=True)
    if "elevenlabs_api_key" in patch:
        key = (patch.pop("elevenlabs_api_key") or "").strip()
        row.elevenlabs_api_key_enc = encrypt_secret(key) if key else None
        row.elevenlabs_api_key_last4 = last4(key) if key else None
    if "openai_api_key" in patch:
        key = (patch.pop("openai_api_key") or "").strip()
        row.openai_api_key_enc = encrypt_secret(key) if key else None
        row.openai_api_key_last4 = last4(key) if key else None
    for k, v in patch.items():
        if v is not None:
            setattr(row, k, v)
    if row.engine == "gpt_live" and row.openai_api_key_enc is None:
        raise ValueError("Per usare GPT-Live serve una API key OpenAI")
    if row.engine == "pipecat" and "elevenlabs" in (row.stt_provider, row.tts_provider) and row.elevenlabs_api_key_enc is None:
        raise ValueError("Per usare ElevenLabs serve una API key")
    if row.engine == "pipecat" and row.tts_provider == "elevenlabs" and not row.elevenlabs_voice_id:
        raise ValueError("Scegli una voce ElevenLabs prima di attivarla")
    await session.commit()
    await session.refresh(row)
    return VoiceSettingsOut.from_row(row)


async def resolve(session: AsyncSession) -> ResolvedVoiceConfig:
    r = await get_row(session)
    return ResolvedVoiceConfig(
        stt_provider=r.stt_provider,
        tts_provider=r.tts_provider,
        whisper_model=r.whisper_model,
        kokoro_voice=r.kokoro_voice,
        elevenlabs_api_key=decrypt_secret(r.elevenlabs_api_key_enc) if r.elevenlabs_api_key_enc else None,
        elevenlabs_voice_id=r.elevenlabs_voice_id,
        elevenlabs_tts_model=r.elevenlabs_tts_model,
        elevenlabs_stt_model=r.elevenlabs_stt_model,
        turn_end_delay_ms=r.turn_end_delay_ms,
        engine=r.engine,
        openai_api_key=decrypt_secret(r.openai_api_key_enc) if r.openai_api_key_enc else None,
        gpt_live_model=r.gpt_live_model,
        gpt_live_voice=r.gpt_live_voice,
    )


# ------------------------------------------------------------------ ElevenLabs REST (dashboard)
def _tts_body(text: str, model: str) -> dict:
    body = {"text": text, "model_id": model}
    # language_code è accettato solo dai modelli v2.5
    if model.endswith("_v2_5"):
        body["language_code"] = "it"
    return body


async def _key(session: AsyncSession) -> str:
    cfg = await resolve(session)
    if not cfg.elevenlabs_api_key:
        raise ElevenLabsError("Nessuna API key ElevenLabs salvata")
    return cfg.elevenlabs_api_key


async def list_voices(session: AsyncSession) -> list[dict]:
    key = await _key(session)
    try:
        async with httpx.AsyncClient(base_url=ELEVEN_API, timeout=20) as client:
            r = await client.get("/v2/voices", params={"page_size": 100}, headers={"xi-api-key": key})
    except httpx.HTTPError as exc:
        raise ElevenLabsError(f"ElevenLabs non raggiungibile: {exc}") from exc
    if r.status_code != 200:
        raise _explain(r)
    voices = []
    for v in r.json().get("voices", []):
        labels = v.get("labels") or {}
        langs = [vl.get("language") for vl in (v.get("verified_languages") or []) if vl.get("language")]
        voices.append(
            {
                "voice_id": v["voice_id"],
                "name": v.get("name", v["voice_id"]),
                "category": v.get("category"),
                "description": labels.get("description") or labels.get("descriptive"),
                "gender": labels.get("gender"),
                "accent": labels.get("accent"),
                "languages": sorted(set(langs)),
                "preview_url": v.get("preview_url"),
            }
        )
    # prima le voci che dichiarano l'italiano
    voices.sort(key=lambda v: ("it" not in v["languages"], v["name"].lower()))
    return voices


async def synthesize_preview(session: AsyncSession, text: str, voice_id: str | None, model: str | None) -> dict:
    """Genera un breve audio di prova: torna mp3 in base64 e il tempo al primo byte."""
    import time

    cfg = await resolve(session)
    key = await _key(session)
    voice = voice_id or cfg.elevenlabs_voice_id
    if not voice:
        raise ElevenLabsError("Scegli una voce")
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(base_url=ELEVEN_API, timeout=30) as client:
            r = await client.post(
                f"/v1/text-to-speech/{voice}",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": key},
                json=_tts_body(text, model or cfg.elevenlabs_tts_model),
            )
    except httpx.HTTPError as exc:
        raise ElevenLabsError(f"ElevenLabs non raggiungibile: {exc}") from exc
    if r.status_code != 200:
        raise _explain(r)
    return {"audio_b64": base64.b64encode(r.content).decode(), "mime": "audio/mpeg", "latency_ms": round((time.perf_counter() - t0) * 1000)}
