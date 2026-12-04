import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Brain, ExternalLink, Loader2, Plus, Send, Trash2 } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/input"
import { ErrorBox } from "@/components/ui/misc"
import { api, postSSE } from "@/lib/api"
import { ChatMessage, Memory, MyConversation, Source } from "@/lib/schemas"
import { cn, fmtDateTime } from "@/lib/utils"

const SUGGESTIONS = [
  "Quanto costa la spedizione express?",
  "Come faccio un reso?",
  "La lampadina non si collega al Wi-Fi",
  "Posso pagare a rate?",
  "Avete uno showroom a Roma?",
]

type UIMessage = ChatMessage & { pending?: boolean }

export function ChatPage() {
  const qc = useQueryClient()
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<UIMessage[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  const conversations = useQuery({ queryKey: ["my-conversations"], queryFn: () => api("/api/chat/conversations", z.array(MyConversation)) })
  const memories = useQuery({ queryKey: ["my-memories"], queryFn: () => api("/api/me/memories", z.array(Memory)) })
  const forget = useMutation({
    mutationFn: () => api("/api/me/memories", z.object({ deleted: z.number() }), { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["my-memories"] }),
  })

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" })
  }, [messages])

  async function openConversation(id: string) {
    abortRef.current?.abort()
    setConversationId(id)
    setMessages(await api(`/api/chat/conversations/${id}/messages`, z.array(ChatMessage)))
  }

  function newConversation() {
    abortRef.current?.abort()
    setConversationId(null)
    setMessages([])
    setError(null)
  }

  async function send(text: string) {
    if (!text.trim() || busy) return
    setError(null)
    setBusy(true)
    setInput("")
    let convId = conversationId
    try {
      if (!convId) {
        const conv = await api("/api/chat/conversations", z.object({ id: z.string() }), { method: "POST", json: { channel: "web" } })
        convId = conv.id
        setConversationId(conv.id)
      }
      setMessages((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "", pending: true }])
      const update = (fn: (last: UIMessage) => UIMessage) => setMessages((m) => [...m.slice(0, -1), fn(m[m.length - 1])])

      abortRef.current = new AbortController()
      for await (const ev of postSSE(`/api/chat/conversations/${convId}/messages`, { text }, abortRef.current.signal)) {
        if (ev.event === "token") update((l) => ({ ...l, content: l.content + (ev.data as string) }))
        else if (ev.event === "message") update((l) => ({ ...l, content: (ev.data as { content: string }).content }))
        else if (ev.event === "sources") update((l) => ({ ...l, sources: z.array(Source).parse(ev.data) }))
        else if (ev.event === "error") update((l) => ({ ...l, content: `⚠️ ${ev.data as string}` }))
        else if (ev.event === "done") update((l) => ({ ...l, pending: false }))
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError(e)
    } finally {
      setBusy(false)
      // il post-turno (memoria, etichette) gira in background sul server
      setTimeout(() => {
        qc.invalidateQueries({ queryKey: ["my-conversations"] })
        qc.invalidateQueries({ queryKey: ["my-memories"] })
      }, 1500)
    }
  }

  return (
    <div className="mx-auto grid h-[calc(100dvh-3.5rem-1px)] max-w-7xl grid-cols-1 gap-4 p-4 lg:grid-cols-[260px_1fr_280px]">
      {/* Storico */}
      <aside className="hidden min-h-0 flex-col gap-2 lg:flex">
        <Button variant="outline" onClick={newConversation} className="justify-start">
          <Plus /> Nuova conversazione
        </Button>
        <div className="min-h-0 flex-1 space-y-1 overflow-y-auto">
          {conversations.data?.map((c) => (
            <button
              key={c.id}
              onClick={() => openConversation(c.id)}
              className={cn(
                "w-full rounded-md px-3 py-2 text-left text-sm hover:bg-muted cursor-pointer",
                c.id === conversationId && "bg-muted",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate">{c.topic ?? "Conversazione"}</span>
                <Badge variant="outline">{c.channel}</Badge>
              </div>
              <div className="text-xs text-muted-foreground">
                {fmtDateTime(c.started_at)} · {c.turns} {c.turns === 1 ? "domanda" : "domande"}
              </div>
            </button>
          ))}
        </div>
      </aside>

      {/* Chat */}
      <section className="flex min-h-0 flex-col rounded-xl border bg-card">
        <div ref={scrollRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
          {messages.length === 0 && (
            <div className="mx-auto flex max-w-md flex-col items-center gap-4 py-12 text-center">
              <span className="grid size-12 place-items-center rounded-full bg-accent text-xl text-accent-foreground shadow-[0_0_30px_-4px_var(--accent)]">✦</span>
              <div>
                <h2 className="font-semibold">Ciao! Come posso aiutarti?</h2>
                <p className="text-sm text-muted-foreground">Rispondo usando la knowledge base di Lumen Casa e ti indico sempre la fonte.</p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => send(s)} className="rounded-full border px-3 py-1 text-xs hover:bg-muted cursor-pointer">
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
              <div
                className={cn(
                  "max-w-[85%] rounded-2xl px-4 py-2.5 text-sm",
                  m.role === "user" ? "rounded-br-sm bg-primary text-primary-foreground" : "rounded-bl-sm bg-muted",
                )}
              >
                {m.pending && !m.content ? (
                  <span className="flex items-center gap-2 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" /> Cerco nella knowledge base…
                  </span>
                ) : (
                  <div className="prose-chat">
                    <Markdown remarkPlugins={[remarkGfm]}>{m.content}</Markdown>
                  </div>
                )}
                {m.sources && m.sources.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5 border-t border-border/60 pt-2">
                    {m.sources.map((s) => (
                      <a
                        key={s.url}
                        href={s.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-full bg-card px-2 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
                      >
                        <ExternalLink className="size-3" /> {s.title}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {error !== null && <ErrorBox error={error} />}
        </div>
        <form
          className="flex items-end gap-2 border-t p-3"
          onSubmit={(e) => {
            e.preventDefault()
            send(input)
          }}
        >
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                send(input)
              }
            }}
            placeholder="Scrivi la tua domanda…"
            rows={1}
            className="max-h-40 min-h-10 resize-none"
          />
          <Button type="submit" size="icon" disabled={busy || !input.trim()} aria-label="Invia">
            {busy ? <Loader2 className="animate-spin" /> : <Send />}
          </Button>
        </form>
      </section>

      {/* Memoria */}
      <aside className="hidden min-h-0 lg:block">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Brain className="size-4" /> Cosa ricorda l'assistente
            </CardTitle>
            <p className="text-xs text-muted-foreground">Memoria a lungo termine, solo tua. Niente dati di contatto o pagamento.</p>
          </CardHeader>
          <CardContent className="space-y-2">
            {memories.data?.length ? (
              <>
                <ul className="space-y-1.5 text-sm">
                  {memories.data.map((m) => (
                    <li key={m.key} className="rounded-md bg-muted px-2.5 py-1.5">
                      {m.fact}
                    </li>
                  ))}
                </ul>
                <Button variant="ghost" size="sm" onClick={() => forget.mutate()} disabled={forget.isPending}>
                  <Trash2 /> Dimentica tutto
                </Button>
              </>
            ) : (
              <p className="text-sm text-muted-foreground">Ancora niente. Prova: "Mi chiamo Mario e ho una lampada Aura E27".</p>
            )}
          </CardContent>
        </Card>
      </aside>
    </div>
  )
}
