"""Adapter STT/TTS per la pipeline vocale. Scelti dalla dashboard admin (tabella voice_settings).

Aggiungere un provider = registrare una factory qui. Locali (gratis): Whisper + Kokoro.
Cloud a bassa latenza: ElevenLabs Scribe realtime + ElevenLabs TTS (WebSocket, streaming).
"""
from __future__ import annotations

from pipecat.services.stt_service import STTService
from pipecat.services.tts_service import TTSService
from pipecat.transcriptions.language import Language

from app.config import get_settings
from app.core.registry import Registry
from app.voice.settings import ResolvedVoiceConfig

STT_PROVIDERS: Registry[STTService] = Registry("provider STT")
TTS_PROVIDERS: Registry[TTSService] = Registry("provider TTS")


@STT_PROVIDERS.register("whisper")
def _whisper(cfg: ResolvedVoiceConfig) -> STTService:
    from pipecat.services.whisper.stt import WhisperSTTService

    s = get_settings()
    return WhisperSTTService(
        device=s.voice_stt_device,
        compute_type=s.voice_stt_compute_type,
        settings=WhisperSTTService.Settings(model=cfg.whisper_model, language=Language.IT),
    )


@STT_PROVIDERS.register("elevenlabs")
def _eleven_stt(cfg: ResolvedVoiceConfig) -> STTService:
    from pipecat.services.elevenlabs.stt import CommitStrategy, ElevenLabsRealtimeSTTService

    assert cfg.elevenlabs_api_key, "API key ElevenLabs mancante"
    # Commit MANUAL: il turno lo chiude il nostro VAD Silero (stesso comportamento di Whisper)
    return ElevenLabsRealtimeSTTService(
        api_key=cfg.elevenlabs_api_key,
        commit_strategy=CommitStrategy.MANUAL,
        settings=ElevenLabsRealtimeSTTService.Settings(model=cfg.elevenlabs_stt_model, language=Language.IT),
    )


@TTS_PROVIDERS.register("kokoro")
def _kokoro(cfg: ResolvedVoiceConfig) -> TTSService:
    from pipecat.services.kokoro.tts import KokoroTTSService

    return KokoroTTSService(settings=KokoroTTSService.Settings(voice=cfg.kokoro_voice, language=Language.IT))


@TTS_PROVIDERS.register("elevenlabs")
def _eleven_tts(cfg: ResolvedVoiceConfig) -> TTSService:
    from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

    assert cfg.elevenlabs_api_key and cfg.elevenlabs_voice_id, "API key o voce ElevenLabs mancanti"
    return ElevenLabsTTSService(
        api_key=cfg.elevenlabs_api_key,
        settings=ElevenLabsTTSService.Settings(
            voice=cfg.elevenlabs_voice_id,
            model=cfg.elevenlabs_tts_model,
            language=Language.IT,
        ),
    )
