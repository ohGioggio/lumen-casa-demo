import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Check, KeyRound, Loader2, Play, RefreshCw, Save } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input, Label, Select } from "@/components/ui/input"
import { ErrorBox, Skeleton } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { ElevenVoice, VoicePreview, VoiceSettings } from "@/lib/schemas"
import { cn } from "@/lib/utils"

type Draft = {
  engine: VoiceSettings["engine"]
  gpt_live_model: string
  gpt_live_voice: string
  stt_provider: VoiceSettings["stt_provider"]
  tts_provider: VoiceSettings["tts_provider"]
  elevenlabs_voice_id: string | null
  elevenlabs_voice_name: string | null
  elevenlabs_tts_model: string
  turn_end_delay_ms: number
}

function Option({ active, onClick, title, desc, badge }: { active: boolean; onClick: () => void; title: string; desc: string; badge?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn("flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors cursor-pointer", active ? "border-ring bg-accent/10" : "hover:bg-muted")}
    >
      <span className={cn("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full border", active && "border-ring bg-accent")}>
        {active && <Check className="size-3" />}
      </span>
      <span className="flex-1">
        <span className="flex items-center gap-2 text-sm font-medium">
          {title} {badge && <Badge variant="outline">{badge}</Badge>}
        </span>
        <span className="text-xs text-muted-foreground">{desc}</span>
      </span>
    </button>
  )
}

export function VoicePage() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ["voice-settings"], queryFn: () => api("/api/admin/voice-settings", VoiceSettings) })
  const [draft, setDraft] = useState<Draft | null>(null)
  const [key, setKey] = useState("")
  const [filter, setFilter] = useState("")
  const audio = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    if (q.data && !draft)
      setDraft({
        engine: q.data.engine,
        gpt_live_model: q.data.gpt_live_model,
        gpt_live_voice: q.data.gpt_live_voice,
        stt_provider: q.data.stt_provider,
        tts_provider: q.data.tts_provider,
        elevenlabs_voice_id: q.data.elevenlabs_voice_id,
        elevenlabs_voice_name: q.data.elevenlabs_voice_name,
        elevenlabs_tts_model: q.data.elevenlabs_tts_model,
        turn_end_delay_ms: q.data.turn_end_delay_ms,
      })
  }, [q.data, draft])

  const [openaiKey, setOpenaiKey] = useState("")
  const saveOpenaiKey = useMutation({
    mutationFn: (k: string) => api("/api/admin/voice-settings", VoiceSettings, { method: "PATCH", json: { openai_api_key: k } }),
    onSuccess: (d) => {
      setOpenaiKey("")
      qc.setQueryData(["voice-settings"], d)
    },
  })
  const saveKey = useMutation({
    mutationFn: (k: string) => api("/api/admin/voice-settings", VoiceSettings, { method: "PATCH", json: { elevenlabs_api_key: k } }),
    onSuccess: (d) => {
      setKey("")
      qc.setQueryData(["voice-settings"], d)
      qc.invalidateQueries({ queryKey: ["eleven-voices"] })
    },
  })
  const save = useMutation({
    mutationFn: (d: Draft) => api("/api/admin/voice-settings", VoiceSettings, { method: "PATCH", json: d }),
    onSuccess: (d) => {
      qc.setQueryData(["voice-settings"], d)
      qc.invalidateQueries({ queryKey: ["capabilities"] })
    },
  })
  const voices = useQuery({
    queryKey: ["eleven-voices"],
    queryFn: () => api("/api/admin/voice-settings/elevenlabs/voices", z.array(ElevenVoice)),
    enabled: !!q.data?.elevenlabs_has_key,
    staleTime: 5 * 60_000,
  })
  const preview = useMutation({
    mutationFn: (p: { voice_id: string; model: string }) => api("/api/admin/voice-settings/elevenlabs/preview", VoicePreview, { method: "POST", json: p }),
    onSuccess: (r) => {
      audio.current?.pause()
      audio.current = new Audio(`data:${r.mime};base64,${r.audio_b64}`)
      audio.current.play().catch(() => {})
    },
  })

  const filtered = useMemo(
    () => (voices.data ?? []).filter((v) => !filter || `${v.name} ${v.description ?? ""} ${v.accent ?? ""}`.toLowerCase().includes(filter.toLowerCase())),
    [voices.data, filter],
  )

  if (q.isLoading || !draft) return <Skeleton className="h-96" />
  if (q.error) return <ErrorBox error={q.error} />
  const s = q.data!
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d!, ...patch }))
  const needsEleven = draft.stt_provider === "elevenlabs" || draft.tts_provider === "elevenlabs"
  const dirty =
    draft.engine !== s.engine ||
    draft.gpt_live_model !== s.gpt_live_model ||
    draft.gpt_live_voice !== s.gpt_live_voice ||
    draft.stt_provider !== s.stt_provider ||
    draft.tts_provider !== s.tts_provider ||
    draft.elevenlabs_voice_id !== s.elevenlabs_voice_id ||
    draft.elevenlabs_tts_model !== s.elevenlabs_tts_model ||
    draft.turn_end_delay_ms !== s.turn_end_delay_ms

  const saveButton = (
    <>
      {save.error && <ErrorBox error={save.error} />}
      <Button className="w-full" disabled={!dirty || save.isPending} onClick={() => save.mutate(draft)}>
        {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} Salva configurazione voce
      </Button>
      <p className="text-center text-xs text-muted-foreground">Vale dalla prossima chiamata.</p>
    </>
  )

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Motore voce</CardTitle>
          <CardDescription>In entrambi i casi le risposte vengono dal nostro agente con la knowledge base: cambia chi ascolta e chi parla.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2 md:grid-cols-2">
          <Option
            active={draft.engine === "pipecat"}
            onClick={() => set({ engine: "pipecat" })}
            title="Pipeline Pipecat"
            desc="Trascrizione, agente e voce separati (Whisper/ElevenLabs, Kokoro/ElevenLabs). Massimo controllo."
          />
          <Option
            active={draft.engine === "gpt_live"}
            onClick={() => set({ engine: "gpt_live" })}
            title="OpenAI GPT-Live"
            badge={draft.gpt_live_model}
            desc="Full-duplex: ascolta mentre parla, gestisce pause e interruzioni da solo. Delega al nostro agente."
          />
        </CardContent>
      </Card>

      {draft.engine === "gpt_live" ? (
        <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
          <Card>
            <CardHeader>
              <CardTitle>GPT-Live</CardTitle>
              <CardDescription>
                L'audio va diretto tra browser e OpenAI. Quando serve un'informazione, GPT-Live la chiede al nostro backend, che risponde con
                l'agente e la KB. Costo indicativo: $0,05 al minuto di attività, più l'LLM del nostro agente.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1">
                <Label className="flex items-center gap-1">
                  <KeyRound className="size-3" /> API key OpenAI {s.openai_key_hint && <Badge variant="good">{s.openai_key_hint}</Badge>}
                </Label>
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault()
                    saveOpenaiKey.mutate(openaiKey)
                  }}
                >
                  <Input type="password" autoComplete="off" value={openaiKey} onChange={(e) => setOpenaiKey(e.target.value)} placeholder={s.openai_has_key ? "Sostituisci la key" : "sk-proj-…"} />
                  <Button type="submit" variant="outline" disabled={!openaiKey || saveOpenaiKey.isPending}>
                    Salva key
                  </Button>
                </form>
                <p className="text-xs text-muted-foreground">Cifrata nel database, mai restituita. Serve una key di progetto con accesso al modello.</p>
                {saveOpenaiKey.error && <ErrorBox error={saveOpenaiKey.error} />}
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label>Modello</Label>
                  <Input value={draft.gpt_live_model} onChange={(e) => set({ gpt_live_model: e.target.value.trim() })} />
                </div>
                <div className="space-y-1">
                  <Label>Voce</Label>
                  <Input value={draft.gpt_live_voice} onChange={(e) => set({ gpt_live_voice: e.target.value.trim() })} placeholder="marin" />
                </div>
              </div>
            </CardContent>
          </Card>
          <div className="space-y-4">{saveButton}</div>
        </div>
      ) : (
    <div className="grid gap-4 lg:grid-cols-[1fr_1.2fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle>Trascrizione (STT)</CardTitle>
            <CardDescription>Cosa trasforma la voce del cliente in testo. Il turno lo chiude sempre il VAD Silero locale.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <Option active={draft.stt_provider === "whisper"} onClick={() => set({ stt_provider: "whisper" })} title="Whisper locale" badge={s.whisper_model} desc="Gratis, gira sul PC. Trascrive a fine frase." />
            <Option
              active={draft.stt_provider === "elevenlabs"}
              onClick={() => set({ stt_provider: "elevenlabs" })}
              title="ElevenLabs Scribe realtime"
              badge={s.elevenlabs_stt_model}
              desc="Streaming mentre parli: il testo è pronto appena finisci la frase."
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Voce (TTS)</CardTitle>
            <CardDescription>La risposta arriva in streaming: il bot inizia a parlare alla prima frase.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <Option active={draft.tts_provider === "kokoro"} onClick={() => set({ tts_provider: "kokoro" })} title="Kokoro locale" badge={s.kokoro_voice} desc="Gratis, gira sul PC. Qualità discreta." />
            <Option
              active={draft.tts_provider === "elevenlabs"}
              onClick={() => set({ tts_provider: "elevenlabs" })}
              title="ElevenLabs"
              badge={draft.elevenlabs_voice_name ?? "nessuna voce"}
              desc="Voce naturale, streaming via WebSocket, bassa latenza."
            />
            {draft.tts_provider === "elevenlabs" && (
              <div className="space-y-1 pt-2">
                <Label>Modello</Label>
                <Select value={draft.elevenlabs_tts_model} onChange={(e) => set({ elevenlabs_tts_model: e.target.value })} className="w-full">
                  {Object.entries(s.tts_models).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </Select>
              </div>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Pazienza a fine frase</CardTitle>
            <CardDescription>
              Quanto silenzio aspettare dopo che il cliente ha smesso di parlare prima di far lavorare l'agente. Più alto = meno risposte a pezzi se
              il cliente fa una pausa, ma risposta un po' più lenta.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span>{(draft.turn_end_delay_ms / 1000).toLocaleString("it-IT", { minimumFractionDigits: 1 })} secondi</span>
              <span className="text-xs text-muted-foreground">
                {draft.turn_end_delay_ms < 700 ? "scattante" : draft.turn_end_delay_ms <= 1400 ? "naturale" : "molto paziente"}
              </span>
            </div>
            <input
              type="range"
              min={200}
              max={3000}
              step={100}
              value={draft.turn_end_delay_ms}
              onChange={(e) => set({ turn_end_delay_ms: Number(e.target.value) })}
              className="w-full accent-[var(--accent)]"
              aria-label="Pausa prima di rispondere"
            />
          </CardContent>
        </Card>
        {saveButton}
      </div>

      <Card className={cn(!needsEleven && !s.elevenlabs_has_key && "opacity-80")}>
        <CardHeader>
          <CardTitle>ElevenLabs</CardTitle>
          <CardDescription>La key è cifrata nel database e non viene mai restituita: qui vedi solo le ultime 4 cifre.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1">
            <Label className="flex items-center gap-1">
              <KeyRound className="size-3" /> API key {s.elevenlabs_key_hint && <Badge variant="good">{s.elevenlabs_key_hint}</Badge>}
            </Label>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                saveKey.mutate(key)
              }}
            >
              <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={s.elevenlabs_has_key ? "Sostituisci la key" : "sk_…"} />
              <Button type="submit" variant="outline" disabled={!key || saveKey.isPending}>
                Salva key
              </Button>
            </form>
            {saveKey.error && <ErrorBox error={saveKey.error} />}
          </div>

          {s.elevenlabs_has_key && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <Label>Scegli la voce (prima quelle con italiano verificato)</Label>
                <Button variant="ghost" size="sm" onClick={() => voices.refetch()} aria-label="Ricarica voci">
                  <RefreshCw className={cn(voices.isFetching && "animate-spin")} />
                </Button>
              </div>
              <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filtra per nome o stile" />
              {voices.error && (
                <div className="space-y-2">
                  <ErrorBox error={voices.error} />
                  <ManualVoice
                    onPick={(id) => set({ elevenlabs_voice_id: id, elevenlabs_voice_name: id, tts_provider: "elevenlabs" })}
                    onPreview={(id) => preview.mutate({ voice_id: id, model: draft.elevenlabs_tts_model })}
                    busy={preview.isPending}
                  />
                </div>
              )}
              {voices.isLoading && <Skeleton className="h-64" />}
              <div className="max-h-[28rem] space-y-1.5 overflow-y-auto pr-1">
                {filtered.map((v) => {
                  const active = draft.elevenlabs_voice_id === v.voice_id
                  return (
                    <div key={v.voice_id} className={cn("flex items-center gap-3 rounded-lg border p-2.5", active && "border-ring bg-accent/10")}>
                      <button type="button" className="flex-1 text-left cursor-pointer" onClick={() => set({ elevenlabs_voice_id: v.voice_id, elevenlabs_voice_name: v.name, tts_provider: "elevenlabs" })}>
                        <div className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
                          {v.name}
                          {v.languages.includes("it") && <Badge variant="accent">IT</Badge>}
                          {v.gender && <Badge variant="outline">{v.gender}</Badge>}
                          {v.category && <Badge variant="outline">{v.category}</Badge>}
                        </div>
                        <div className="line-clamp-1 text-xs text-muted-foreground">{[v.description, v.accent].filter(Boolean).join(" · ") || v.voice_id}</div>
                      </button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => preview.mutate({ voice_id: v.voice_id, model: draft.elevenlabs_tts_model })}
                        disabled={preview.isPending && preview.variables?.voice_id === v.voice_id}
                        aria-label={`Ascolta ${v.name}`}
                      >
                        {preview.isPending && preview.variables?.voice_id === v.voice_id ? <Loader2 className="animate-spin" /> : <Play />}
                      </Button>
                    </div>
                  )
                })}
              </div>
              {preview.data && <p className="text-xs text-muted-foreground">Ultima prova generata in {preview.data.latency_ms} ms (audio completo, non streaming).</p>}
              {preview.error && <ErrorBox error={preview.error} />}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
      )}
    </div>
  )
}

/** Se la key non può leggere l'elenco voci, si può incollare il Voice ID dalla Voice Library di ElevenLabs. */
function ManualVoice({ onPick, onPreview, busy }: { onPick: (id: string) => void; onPreview: (id: string) => void; busy: boolean }) {
  const [id, setId] = useState("")
  return (
    <div className="space-y-1 rounded-lg border border-dashed p-3">
      <Label>Oppure incolla un Voice ID</Label>
      <div className="flex gap-2">
        <Input value={id} onChange={(e) => setId(e.target.value.trim())} placeholder="es. 21m00Tcm4TlvDq8ikWAM" />
        <Button variant="outline" size="icon" disabled={!id || busy} onClick={() => onPreview(id)} aria-label="Ascolta">
          <Play />
        </Button>
        <Button variant="outline" disabled={!id} onClick={() => onPick(id)}>
          Usa
        </Button>
      </div>
    </div>
  )
}
