import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createColumnHelper } from "@tanstack/react-table"
import { ChevronLeft, ChevronRight, ShieldCheck } from "lucide-react"
import { useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { DataTable, type SortableFeatures } from "@/components/ui/data-table"
import { Input, Select } from "@/components/ui/input"
import { ErrorBox, Sheet, Skeleton } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { AdminConversationPage, ConversationDetail, type AdminConversation, type SpanEvent } from "@/lib/schemas"
import { cn, fmtDateTime, fmtMs } from "@/lib/utils"
import { useAdminFilters } from "./AdminLayout"

const TOPICS = ["spedizioni", "resi e rimborsi", "pagamenti", "garanzia e assistenza tecnica", "prodotti", "app e installazione", "account e ordini", "orari e contatti", "altro"]
const PAGE = 20
const helper = createColumnHelper<SortableFeatures, AdminConversation>()
const columns = helper.columns([
  helper.accessor("started_at", { header: "Quando", cell: (c) => <span className="whitespace-nowrap">{fmtDateTime(c.getValue())}</span> }),
  helper.accessor("customer", { header: "Cliente", cell: (c) => <span className="font-mono text-xs">{c.getValue()}</span> }),
  helper.accessor("channel", { header: "Canale", cell: (c) => <Badge variant="outline">{c.getValue()}</Badge> }),
  helper.accessor("caller", { header: "Numero", cell: (c) => <span className="font-mono text-xs">{c.getValue() ?? "-"}</span> }),
  helper.accessor("topic", { header: "Tema", cell: (c) => c.getValue() ?? "-" }),
  helper.accessor("intent", { header: "Richiesta", cell: (c) => <span className="line-clamp-1 max-w-64 first-letter:uppercase">{c.getValue() ?? "-"}</span> }),
  helper.accessor("turns", { header: "Turni", cell: (c) => <span className="tabular-nums">{c.getValue()}</span> }),
  helper.accessor((r) => (r.redirected_to_site ? 0 : r.resolved ? 2 : 1), {
    id: "esito",
    header: "Esito",
    cell: (c) => {
      const r = c.row.original
      if (r.resolved === null) return <Badge>in analisi</Badge>
      if (r.redirected_to_site) return <Badge variant="warn">rimandata al sito</Badge>
      return r.resolved ? <Badge variant="good">risolta</Badge> : <Badge variant="bad">non risolta</Badge>
    },
  }),
  helper.accessor("groundedness", {
    header: "Fondatezza",
    cell: (c) => (c.getValue() === null ? "-" : <span className="tabular-nums">{c.getValue()!.toFixed(2)}</span>),
  }),
])

export function ConversationsPage() {
  const [page, setPage] = useState(0)
  const [channel, setChannel] = useState("")
  const [topic, setTopic] = useState("")
  const [caller, setCaller] = useState("")
  const [callerQ, setCallerQ] = useState("")
  const from = useAdminFilters((s) => s.from)
  const to = useAdminFilters((s) => s.to)
  const [selected, setSelected] = useState<string | null>(null)

  const params = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE) })
  if (channel) params.set("channel", channel)
  if (topic) params.set("topic", topic)
  if (callerQ) params.set("caller", callerQ)
  if (from) params.set("date_from", from)
  if (from && to) params.set("date_to", to)
  const list = useQuery({
    queryKey: ["admin-conversations", page, channel, topic, callerQ, from, to],
    queryFn: () => api(`/api/admin/conversations?${params}`, AdminConversationPage),
    placeholderData: keepPreviousData,
  })
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE))

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <CardTitle>Conversazioni</CardTitle>
          <p className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
            <ShieldCheck className="size-3.5" /> Clienti pseudonimizzati, testi redatti, numeri salvati solo come impronta: si cercano ma non si leggono
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              setCallerQ(caller.trim())
              setPage(0)
            }}
          >
            <Input value={caller} onChange={(e) => setCaller(e.target.value)} placeholder="Cerca numero (es. 347 123 4567)" className="w-56" aria-label="Numero chiamante" />
          </form>
          <Select value={channel} onChange={(e) => (setChannel(e.target.value), setPage(0))} aria-label="Canale">
            <option value="">Tutti i canali</option>
            <option value="web">Web</option>
            <option value="voice">Voce</option>
            <option value="terminal">Terminale</option>
          </Select>
          <Select value={topic} onChange={(e) => (setTopic(e.target.value), setPage(0))} aria-label="Tema">
            <option value="">Tutti i temi</option>
            {TOPICS.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </Select>
        </div>
      </CardHeader>
      <CardContent>
        {list.error && <ErrorBox error={list.error} />}
        {list.isLoading ? <Skeleton className="h-96" /> : <DataTable columns={columns} data={list.data?.items ?? []} onRowClick={(r) => setSelected(r.id)} />}
        <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
          <span>{list.data?.total ?? 0} conversazioni</span>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              <ChevronLeft />
            </Button>
            Pagina {page + 1} di {pages}
            <Button variant="outline" size="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>
              <ChevronRight />
            </Button>
          </div>
        </div>
      </CardContent>
      <Sheet open={selected !== null} onClose={() => setSelected(null)} title="Dettaglio conversazione">
        {selected && <Detail id={selected} />}
      </Sheet>
    </Card>
  )
}

function Detail({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["admin-conversation", id], queryFn: () => api(`/api/admin/conversations/${id}`, ConversationDetail) })
  if (q.isLoading) return <Skeleton className="h-96" />
  if (q.error) return <ErrorBox error={q.error} />
  const d = q.data!
  const traces = Object.values(
    d.events.reduce<Record<string, SpanEvent[]>>((acc, e) => {
      ;(acc[e.trace_id] ??= []).push(e)
      return acc
    }, {}),
  )
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        <Badge variant="outline">{d.channel}</Badge>
        {d.topic && <Badge>{d.topic}</Badge>}
        {d.redirected_to_site && <Badge variant="warn">rimandata al sito</Badge>}
        {d.resolved && <Badge variant="good">risolta</Badge>}
        {d.groundedness !== null && <Badge variant="outline">fondatezza {d.groundedness.toFixed(2)}</Badge>}
      </div>
      <section className="space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Messaggi (redatti)</h3>
        {d.messages.map((m, i) => (
          <div key={i} className={cn("rounded-lg px-3 py-2 text-sm", m.role === "user" ? "bg-muted" : "border")}>
            <div className="mb-0.5 text-[11px] text-muted-foreground">{m.role === "user" ? "Cliente" : "Assistente"}</div>
            <div className="whitespace-pre-wrap">{m.content}</div>
          </div>
        ))}
      </section>
      <section className="space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Trace per turno</h3>
        {traces.map((spans, i) => (
          <Waterfall key={i} spans={spans} />
        ))}
      </section>
    </div>
  )
}

const KIND_COLOR: Record<string, string> = {
  turn: "var(--muted-foreground)",
  llm: "var(--chart-1)",
  tool: "var(--chart-2)",
  retrieval: "var(--chart-3)",
  classifier: "var(--chart-4)",
  guardrail: "var(--ring)",
}

/** Waterfall degli span di un turno: tempo relativo all'inizio del turno. */
function Waterfall({ spans }: { spans: SpanEvent[] }) {
  const t0 = Math.min(...spans.map((s) => new Date(s.started_at).getTime()))
  const end = Math.max(...spans.map((s) => new Date(s.started_at).getTime() + s.duration_ms))
  const total = Math.max(1, end - t0)
  const sorted = [...spans].sort((a, b) => (a.kind === "turn" ? -1 : b.kind === "turn" ? 1 : new Date(a.started_at).getTime() - new Date(b.started_at).getTime()))
  return (
    <div className="space-y-1 rounded-lg border p-3">
      {sorted.map((s) => {
        const left = ((new Date(s.started_at).getTime() - t0) / total) * 100
        const width = Math.max(0.8, (s.duration_ms / total) * 100)
        return (
          <div key={s.span_id} className="grid grid-cols-[170px_1fr_64px] items-center gap-2 text-xs" title={JSON.stringify(s.attributes ?? {})}>
            <span className="truncate">
              <span className="text-muted-foreground">{s.kind}</span> <span className="font-mono">{s.name}</span>
            </span>
            <div className="relative h-3 rounded bg-muted">
              <div
                className={cn("absolute h-3 rounded", s.status === "error" && "ring-2 ring-destructive")}
                style={{ left: `${left}%`, width: `${width}%`, background: KIND_COLOR[s.kind] ?? "var(--chart-1)" }}
              />
            </div>
            <span className="text-right tabular-nums text-muted-foreground">{fmtMs(s.duration_ms)}</span>
          </div>
        )
      })}
    </div>
  )
}
