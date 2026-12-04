"""Canale voce: chiamata simulata nel browser con Pipecat.

Pipeline:  microfono (WebRTC p2p) -> VAD Silero -> STT -> AgentBridge -> TTS -> altoparlante
STT e TTS si scelgono dalla dashboard (Whisper/Kokoro locali oppure ElevenLabs).

Bassa latenza:
- l'agente vocale fa una sola catena (LLM -> ricerca KB -> LLM), senza sottoagente
- la risposta va al TTS token per token: inizia a parlare alla prima frase, non alla fine
- se il cliente parla sopra il bot, il bot si interrompe
- frase di attesa ("un attimo, controllo") quando l'agente cerca o ci mette più di ~1 s
- quello che il cliente dice mentre l'agente lavora viene messo in coda, non perso
- l'agente parte solo dopo una pausa configurabile (Dashboard -> Voce), così una pausa a metà frase non spezza la domanda

Richiede l'extra "voice":  uv sync --extra voice
"""
from __future__ import annotations

import asyncio
import logging
import random

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import WorkerRunner
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

from app.channels.voice_services import STT_PROVIDERS, TTS_PROVIDERS
from app.config import get_settings
from app.core.ports import ChannelContext
from app.db.session import session_factory
from app.services.conversation import conversation_service
from app.voice import settings as voice_settings

log = logging.getLogger(__name__)

GREETING = "Buongiorno, sono l'assistente virtuale di {company}. Come posso aiutarla?"


FILLERS = [
    "Un attimo, controllo subito.",
    "Certo, verifico un secondo.",
    "Mi dia un momento che guardo.",
    "Vediamo, controllo nelle nostre informazioni.",
]
# Se l'agente non ha ancora detto nulla dopo questo tempo, parte comunque una frase di attesa
FILLER_AFTER_SECS = 1.2


class AgentBridge(FrameProcessor):
    """Trascrizioni -> agente vocale -> testo in streaming verso il TTS.

    Comportamento da centralino umano:
    - se l'agente deve cercare (o ci mette più di ~1 s) dice subito "un attimo, controllo";
    - se il cliente parla mentre l'agente lavora, la frase viene messa in coda e gestita
      subito dopo (non si perde e non si rompe lo stato della conversazione);
    - se il cliente parla sopra il bot, il bot si zittisce (barge-in) e ascolta.
    """

    def __init__(self, ctx: ChannelContext, providers: dict, turn_end_delay: float = 1.0) -> None:
        super().__init__()
        self.ctx = ctx
        self.providers = providers
        # fine turno "con pazienza": dopo l'ultima frase aspettiamo questo silenzio prima di rispondere,
        # così chi fa una pausa a metà frase può continuare senza ricevere risposte a pezzi
        self.turn_end_delay = turn_end_delay
        self._buffer: list[str] = []
        self._turn_timer: asyncio.Task | None = None
        self._task: asyncio.Task | None = None
        self._pending: list[str] = []
        self._bot_speaking = False
        self._user_speaking = False
        self._muted = False  # True dopo un barge-in: il turno corrente finisce in silenzio
        self._last_filler = -1

    async def _notify(self, payload: dict) -> None:
        # Messaggi verso il browser sul data channel (trascrizione live, stato)
        await self.push_frame(OutputTransportMessageUrgentFrame(message=payload))

    def _filler(self) -> str:
        choices = [i for i in range(len(FILLERS)) if i != self._last_filler]
        self._last_filler = random.choice(choices)
        return FILLERS[self._last_filler]

    async def _answer(self, text: str, announce: bool = True) -> None:
        self._muted = False
        if announce:
            await self._notify({"type": "transcript", "role": "user", "text": text})
        await self._notify({"type": "status", "status": "thinking"})
        said_anything = asyncio.Event()
        started = False

        async def say_filler() -> None:
            if said_anything.is_set() or self._muted or self._user_speaking:
                return
            said_anything.set()
            await self.push_frame(TTSSpeakFrame(self._filler()))

        async def filler_timer() -> None:
            await asyncio.sleep(FILLER_AFTER_SECS)
            await say_filler()

        timer = asyncio.create_task(filler_timer())
        streamed, final = [], ""
        try:
            async for ev in conversation_service.run_turn(self.ctx, text):
                if ev.type == "tool_start":
                    await self._notify({"type": "status", "status": "searching"})
                    await say_filler()
                elif ev.type == "token":
                    streamed.append(ev.data)
                    if self._muted:
                        continue  # il cliente ha interrotto: niente audio, ma lo stato resta coerente
                    said_anything.set()
                    timer.cancel()
                    if not started:
                        started = True
                        await self.push_frame(LLMFullResponseStartFrame())
                    await self.push_frame(LLMTextFrame(ev.data))
                elif ev.type == "message":
                    final = ev.data["content"]
                elif ev.type == "error":
                    final = ev.data
            if not streamed and final and not self._muted:
                # provider senza streaming: mandiamo tutto in un colpo
                if not started:
                    started = True
                    await self.push_frame(LLMFullResponseStartFrame())
                await self.push_frame(LLMTextFrame(final))
        finally:
            timer.cancel()
            if started:
                await self.push_frame(LLMFullResponseEndFrame())
        await self._notify(
            {"type": "transcript", "role": "assistant", "text": final or "".join(streamed), "interrupted": self._muted}
        )

    # ------------------------------------------------------------------ fine turno
    def _cancel_turn_timer(self) -> None:
        if self._turn_timer and not self._turn_timer.done():
            self._turn_timer.cancel()
        self._turn_timer = None

    def _schedule_turn_end(self) -> None:
        self._cancel_turn_timer()
        if self._buffer and not self._user_speaking:
            self._turn_timer = self.create_task(self._turn_end_after_silence())

    async def _turn_end_after_silence(self) -> None:
        await asyncio.sleep(self.turn_end_delay)
        text, self._buffer = " ".join(self._buffer), []
        if not text:
            return
        await self._notify({"type": "turn_end"})
        if self._task and not self._task.done():
            self._pending.append(text)
        else:
            self._task = self.create_task(self._run_queue(text, announce=False))

    async def _run_queue(self, first: str, announce: bool = True) -> None:
        text = first
        while True:
            await self._answer(text, announce)
            if not self._pending:
                return
            # quello che il cliente ha detto mentre l'agente lavorava, tutto insieme
            text, self._pending, announce = " ".join(self._pending), [], False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text.strip():
            text = frame.text.strip()
            busy = self._task is not None and not self._task.done()
            # la frase compare subito nella trascrizione; l'agente parte solo dopo la pausa
            await self._notify({"type": "transcript", "role": "user", "text": text, "partial": True, "queued": busy})
            self._buffer.append(text)
            self._schedule_turn_end()
            return
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self._user_speaking = True
            self._cancel_turn_timer()  # sta continuando a parlare: aspettiamo
            if self._bot_speaking:
                # barge-in: il cliente parla sopra il bot -> zittisci il TTS
                self._muted = True
                await self.push_frame(InterruptionFrame())
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._user_speaking = False
            self._schedule_turn_end()
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
        await self.push_frame(frame, direction)


async def run_call(connection: SmallWebRTCConnection, ctx: ChannelContext) -> None:
    try:
        await _run_call(connection, ctx)
    except Exception:
        # Tipicamente: download dei modelli locali fallito o key ElevenLabs non valida
        log.exception("Errore nella chiamata vocale %s", ctx.conversation_id)
        await connection.disconnect()


async def _run_call(connection: SmallWebRTCConnection, ctx: ChannelContext) -> None:
    s = get_settings()
    async with session_factory()() as session:
        cfg = await voice_settings.resolve(session)
    log.info("Chiamata %s: STT=%s TTS=%s", ctx.conversation_id, cfg.stt_provider, cfg.tts_provider)

    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    stt = STT_PROVIDERS.create(cfg.stt_provider, cfg)
    tts = TTS_PROVIDERS.create(cfg.tts_provider, cfg)
    bridge = AgentBridge(ctx, {"stt": cfg.stt_provider, "tts": cfg.tts_provider}, turn_end_delay=cfg.turn_end_delay_ms / 1000)

    pipeline = Pipeline(
        [
            transport.input(),
            VADProcessor(vad_analyzer=SileroVADAnalyzer()),
            stt,
            bridge,
            tts,
            transport.output(),
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=False),
        enable_rtvi=False,
        conversation_id=ctx.conversation_id,
        # i modelli locali al primo avvio possono metterci più dei 20 s di default
        start_timeout_secs=120,
        setup_timeout_secs=120,
    )

    @transport.event_handler("on_client_connected")
    async def _on_connected(_transport, _client):
        await worker.queue_frames(
            [
                OutputTransportMessageUrgentFrame(message={"type": "stack", "stt": cfg.stt_provider, "tts": cfg.tts_provider}),
                TTSSpeakFrame(GREETING.format(company=s.company_name)),
            ]
        )

    @transport.event_handler("on_client_disconnected")
    async def _on_disconnected(_transport, _client):
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()
    log.info("Chiamata terminata: %s", ctx.conversation_id)
