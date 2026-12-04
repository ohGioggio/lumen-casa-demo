"""Scarica in anticipo i modelli locali (gratis), così la prima chat/chiamata non aspetta.

    uv run python -m scripts.prefetch_models            # embedding
    uv run --extra voice python -m scripts.prefetch_models --voice   # + Whisper e Kokoro
"""
from __future__ import annotations

import argparse

from app.config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", action="store_true")
    args = parser.parse_args()
    s = get_settings()

    if s.kb_embedder == "fastembed":
        from fastembed import TextEmbedding

        print(f"Embedding: {s.kb_embedding_model}")
        list(TextEmbedding(s.kb_embedding_model).embed(["prova"]))

    if args.voice:
        from faster_whisper import WhisperModel

        print(f"Whisper: {s.voice_stt_model}")
        WhisperModel(s.voice_stt_model, device=s.voice_stt_device, compute_type=s.voice_stt_compute_type)

        from pipecat.services.kokoro.tts import KokoroTTSService
        from pipecat.transcriptions.language import Language

        print(f"Kokoro: voce {s.voice_tts_voice}")
        KokoroTTSService(settings=KokoroTTSService.Settings(voice=s.voice_tts_voice, language=Language.IT))
    print("Fatto.")


if __name__ == "__main__":
    main()
