import { useQuery } from "@tanstack/react-query"
import { Mic, MicOff, Phone, PhoneOff } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { z } from "zod"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ErrorBox } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { Capabilities } from "@/lib/schemas"
import { cn } from "@/lib/utils"
import { useAuth } from "@/stores/auth"

type Status = "idle" | "connecting" | "live" | "ended"
type Line = { role: "user" | "assistant"; text: string; queued?: boolean; interrupted?: boolean; partial?: boolean; streaming?: boolean; t?: number; end?: number }

// GPT-Live è full duplex: cliente e bot possono parlare insieme. Raggruppiamo i pezzi per ruolo usando
// i timestamp della sessione (non l'ordine di arrivo): un nuovo fumetto solo dopo una pausa vera.
const CAPTION_GAP_MS = 1500

const Answer = z.object({ sdp: z.string(), type: z.string(), pc_id: z.string(), conversation_id: z.string() })
const LiveAnswer = z.object({ sdp: z.string(), type: z.string(), conversation_id: z.string() })

/**
 * Chiamata simulata: WebRTC peer-to-peer verso Pipecat (SmallWebRTC) sul backend.
 * Usiamo le API WebRTC del browser direttamente: nessun SDK, nessun server media.
 */
export function CallPage() {
  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api("/api/capabilities", Capabilities) })
  const [status, setStatus] = useState<Status>("idle")
  const [muted, setMuted] = useState(false)
  const [lines, setLines] = useState<Line[]>([])
  const [error, setError] = useState<unknown>(null)
  const [seconds, setSeconds] = useState(0)
  const [thinking, setThinking] = useState<"" | "thinking" | "searching">("")
  const pcRef = useRef<RTCPeerConnection | null>(null)
  const micRef = useRef<MediaStream | null>(null)
  const audioRef = useRef<HTMLAudioElement>(null)
  const transcriptRef = useRef<HTMLDivElement>(null)

  // il pannello scorre da solo all'ultimo messaggio
  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" })
  }, [lines, thinking])

  useEffect(() => {
    if (status !== "live") return
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [status])

  useEffect(() => () => hangup(), [])

  /** Aggiunge un pezzo di trascrizione in streaming alla bolla corrente dello stesso ruolo. */
  function appendDelta(role: Line["role"], delta: string, startMs?: number, endMs?: number) {
    setLines((l) => {
      const start = startMs ?? (l.length ? (l[l.length - 1].end ?? 0) : 0)
      const end = endMs ?? start
      let idx = -1
      for (let i = l.length - 1; i >= 0; i--) if (l[i].role === role) { idx = i; break }
      const prev = idx >= 0 ? l[idx] : undefined
      if (prev && prev.end !== undefined && start - prev.end < CAPTION_GAP_MS) {
        // stesso fumetto: testo esattamente come arriva (spazi compresi)
        const merged = { ...prev, text: prev.text + delta, end: Math.max(prev.end, end) }
        return [...l.slice(0, idx), merged, ...l.slice(idx + 1)]
      }
      return [...l, { role, text: delta, t: start, end }]
    })
  }

  /** GPT-Live: WebRTC diretto verso OpenAI, la sessione la crea il nostro backend (la key non arriva al browser). */
  async function startLive() {
    setError(null)
    setLines([])
    setSeconds(0)
    setStatus("connecting")
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      micRef.current = mic
      const pc = new RTCPeerConnection()
      pcRef.current = pc
      pc.addTrack(mic.getAudioTracks()[0], mic)
      const events = pc.createDataChannel("oai-events")
      events.onmessage = (e) => {
        try {
          const ev = JSON.parse(e.data)
          if (ev.type === "session.input_transcript.delta") appendDelta("user", ev.delta ?? "", ev.start_ms, ev.end_ms)
          else if (ev.type === "session.output_transcript.delta") {
            appendDelta("assistant", ev.delta ?? "", ev.start_ms, ev.end_ms)
            setThinking("")
          } else if (ev.type === "session.delegation.created") setThinking("searching")
          else if (ev.type === "session.closed") setStatus("ended")
          else if (ev.type === "error") setError(new Error(ev.error?.message ?? "Errore GPT-Live"))
        } catch {
          /* evento non JSON */
        }
      }
      pc.ontrack = (e) => {
        if (e.track.kind === "audio" && audioRef.current) {
          audioRef.current.srcObject = e.streams[0] ?? new MediaStream([e.track])
          audioRef.current.play().catch(() => {})
        }
      }
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") setStatus("live")
        if (["failed", "closed", "disconnected"].includes(pc.connectionState)) setStatus("ended")
      }
      await pc.setLocalDescription(await pc.createOffer())
      await waitIceGathering(pc)
      const answer = await api("/api/voice/live/session", LiveAnswer, { method: "POST", json: { sdp: pc.localDescription!.sdp } })
      await pc.setRemoteDescription({ sdp: answer.sdp, type: "answer" })
    } catch (e) {
      setError(e)
      hangup()
    }
  }

  async function start() {
    if (caps.data?.voice_stack.engine === "gpt_live") return startLive()
    setError(null)
    setLines([])
    setSeconds(0)
    setStatus("connecting")
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      micRef.current = mic
      const pc = new RTCPeerConnection()
      pcRef.current = pc
      // Pipecat si aspetta: transceiver 0 = audio, 1 = video (vuoto)
      pc.addTransceiver(mic.getAudioTracks()[0], { direction: "sendrecv" })
      pc.addTransceiver("video", { direction: "sendrecv" })
      const channel = pc.createDataChannel("chat", { ordered: true })
      channel.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data)
          if (msg.type === "transcript") {
            setLines((l) => {
              const last = l[l.length - 1]
              // pezzi della stessa frase (pausa a metà): li uniamo finché il turno non è chiuso
              if (msg.partial && last?.role === "user" && last.partial) {
                return [...l.slice(0, -1), { ...last, text: `${last.text} ${msg.text}` }]
              }
              return [...l, { role: msg.role, text: msg.text, queued: msg.queued, interrupted: msg.interrupted, partial: msg.partial }]
            })
            if (msg.role === "assistant") setThinking("")
          }
          if (msg.type === "turn_end") setLines((l) => l.map((x) => (x.partial ? { ...x, partial: false } : x)))
          if (msg.type === "status") setThinking(msg.status)
        } catch {
          /* messaggi di servizio */
        }
      }
      pc.ontrack = (e) => {
        if (e.track.kind === "audio" && audioRef.current) {
          audioRef.current.srcObject = new MediaStream([e.track])
          audioRef.current.play().catch(() => {})
        }
      }
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") setStatus("live")
        if (["failed", "closed", "disconnected"].includes(pc.connectionState)) setStatus("ended")
      }

      await pc.setLocalDescription(await pc.createOffer())
      await waitIceGathering(pc)
      const answer = await api("/api/voice/offer", Answer, {
        method: "POST",
        json: { sdp: pc.localDescription!.sdp, type: pc.localDescription!.type },
        headers: { Authorization: `Bearer ${useAuth.getState().token}` },
      })
      await pc.setRemoteDescription({ sdp: answer.sdp, type: answer.type as RTCSdpType })
    } catch (e) {
      setError(e)
      hangup()
    }
  }

  function hangup() {
    pcRef.current?.close()
    pcRef.current = null
    micRef.current?.getTracks().forEach((t) => t.stop())
    micRef.current = null
    setStatus((s) => (s === "idle" ? s : "ended"))
  }

  function toggleMute() {
    micRef.current?.getAudioTracks().forEach((t) => (t.enabled = muted))
    setMuted(!muted)
  }

  const live = status === "live" || status === "connecting"
  const mm = String(Math.floor(seconds / 60)).padStart(2, "0")
  const ss = String(seconds % 60).padStart(2, "0")

  return (
    <div className="mx-auto grid max-w-5xl gap-4 p-4 md:h-[calc(100dvh-3.5rem-1px)] md:grid-cols-[340px_1fr] md:grid-rows-[minmax(0,1fr)]">
      <Card className="flex h-fit flex-col items-center gap-6 p-8">
        <div className="relative grid size-32 place-items-center">
          {status === "live" && <span className="pulse-ring absolute inset-0 rounded-full bg-accent" />}
          <span
            className={cn(
              "relative grid size-28 place-items-center rounded-full text-4xl transition-colors",
              status === "live" ? "bg-accent text-accent-foreground shadow-[0_0_40px_-4px_var(--accent)]" : "bg-muted",
            )}
          >
            ✦
          </span>
        </div>
        <div className="text-center">
          <div className="font-semibold">Assistente Lumen Casa</div>
          <div className="text-sm text-muted-foreground">
            {status === "idle" && "Pronto a chiamare"}
            {status === "connecting" && "Connessione…"}
            {status === "live" && `In chiamata · ${mm}:${ss}${thinking === "searching" ? " · sta controllando…" : thinking ? " · sta pensando…" : ""}`}
            {status === "ended" && "Chiamata terminata"}
          </div>
        </div>
        <div className="flex gap-3">
          {live ? (
            <>
              <Button variant="outline" size="lg" onClick={toggleMute} aria-label={muted ? "Riattiva microfono" : "Muto"}>
                {muted ? <MicOff /> : <Mic />}
              </Button>
              <Button variant="destructive" size="lg" onClick={hangup}>
                <PhoneOff /> Riaggancia
              </Button>
            </>
          ) : (
            <Button variant="accent" size="lg" onClick={start} disabled={caps.data?.voice === false}>
              <Phone /> Chiama
            </Button>
          )}
        </div>
        {caps.data?.voice === false && (
          <p className="text-center text-xs text-muted-foreground">
            Voce non attiva sul backend. Installa l'extra con <code className="font-mono">uv sync --extra voice</code> e imposta{" "}
            <code className="font-mono">VOICE_ENABLED=true</code>.
          </p>
        )}
        <p className="text-center text-xs text-muted-foreground">
          {caps.data?.voice_stack.engine === "gpt_live" && (
            <>
              Motore: <b>OpenAI {caps.data.voice_stack.live_model}</b> (full-duplex). Le risposte vengono dal nostro agente con la knowledge base.
            </>
          )}
          {caps.data && caps.data.voice_stack.engine !== "gpt_live" && (
            <>
              Trascrizione: <b>{caps.data.voice_stack.stt === "elevenlabs" ? "ElevenLabs Scribe" : "Whisper locale"}</b> · Voce:{" "}
              <b>{caps.data.voice_stack.tts === "elevenlabs" ? "ElevenLabs" : "Kokoro locale"}</b>. Si cambia da Dashboard → Voce.
              {(caps.data.voice_stack.stt === "whisper" || caps.data.voice_stack.tts === "kokoro") && " La prima chiamata con i modelli locali può metterci un po'."}
            </>
          )}
        </p>
        <audio ref={audioRef} autoPlay />
      </Card>

      {/* altezza fissa: lo scroll resta dentro il pannello, non nella pagina */}
      <Card className="flex h-[70dvh] min-h-0 flex-col md:h-auto">
        <CardHeader className="shrink-0 border-b pb-3">
          <CardTitle>Trascrizione in diretta</CardTitle>
        </CardHeader>
        <CardContent ref={transcriptRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto pt-4">
          {error !== null && <ErrorBox error={error} />}
          {lines.length === 0 && <p className="text-sm text-muted-foreground">Parla dopo il saluto: la trascrizione comparirà qui.</p>}
          {(lines.every((x) => x.t !== undefined) ? [...lines].sort((a, b) => a.t! - b.t!) : lines).map((l, i) => (
            <div key={i} className={cn("flex", l.role === "user" ? "justify-end" : "justify-start")}>
              <div className={cn("max-w-[85%] rounded-2xl px-4 py-2 text-sm", l.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted", l.interrupted && "opacity-60")}>
                {l.text}
                {l.partial && <div className="mt-1 text-[11px] opacity-70">sto ascoltando…</div>}
                {l.queued && <div className="mt-1 text-[11px] opacity-70">detto mentre l'assistente lavorava: risponde subito dopo</div>}
                {l.interrupted && <div className="mt-1 text-[11px] opacity-70">interrotto dal cliente</div>}
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}

function waitIceGathering(pc: RTCPeerConnection, timeoutMs = 3000): Promise<void> {
  if (pc.iceGatheringState === "complete") return Promise.resolve()
  return new Promise((resolve) => {
    const done = () => {
      pc.removeEventListener("icegatheringstatechange", check)
      resolve()
    }
    const check = () => pc.iceGatheringState === "complete" && done()
    pc.addEventListener("icegatheringstatechange", check)
    setTimeout(done, timeoutMs)
  })
}
