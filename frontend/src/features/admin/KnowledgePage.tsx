import { useQuery } from "@tanstack/react-query"
import { createColumnHelper } from "@tanstack/react-table"
import { ExternalLink, Search } from "lucide-react"
import { useState } from "react"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { DataTable, type SortableFeatures } from "@/components/ui/data-table"
import { Input } from "@/components/ui/input"
import { ErrorBox, Skeleton } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { KBChunk, KBDocument, KBStats } from "@/lib/schemas"
import { fmtBytes, fmtDateTime, fmtInt } from "@/lib/utils"

const helper = createColumnHelper<SortableFeatures, KBDocument>()
const columns = helper.columns([
  helper.accessor("title", {
    header: "Documento",
    cell: (c) => (
      <a href={c.row.original.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:underline">
        {c.getValue()} <ExternalLink className="size-3 text-muted-foreground" />
      </a>
    ),
  }),
  helper.accessor("category", { header: "Categoria", cell: (c) => <Badge variant="outline">{c.getValue() ?? "-"}</Badge> }),
  helper.accessor("chunks", { header: "Chunk", cell: (c) => <span className="tabular-nums">{c.getValue()}</span> }),
  helper.accessor("bytes", { header: "Dimensione", cell: (c) => <span className="tabular-nums">{fmtBytes(c.getValue())}</span> }),
  helper.accessor("updated_at", { header: "Aggiornato", cell: (c) => (c.getValue() ? fmtDateTime(c.getValue()!) : "-") }),
])

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
    </div>
  )
}

export function KnowledgePage() {
  const stats = useQuery({ queryKey: ["kb-stats"], queryFn: () => api("/api/admin/kb/stats", KBStats) })
  const docs = useQuery({ queryKey: ["kb-docs"], queryFn: () => api("/api/admin/kb/documents", z.array(KBDocument)) })
  const [q, setQ] = useState("")
  const [submitted, setSubmitted] = useState("")
  const search = useQuery({
    queryKey: ["kb-search", submitted],
    queryFn: () => api(`/api/admin/kb/search?q=${encodeURIComponent(submitted)}&top_k=5`, z.array(KBChunk)),
    enabled: submitted.length >= 2,
  })
  const s = stats.data

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Knowledge base</CardTitle>
          <CardDescription>Sola lettura: la KB è popolata dalla pipeline del sito, qui la ispezioniamo.</CardDescription>
        </CardHeader>
        <CardContent>
          {stats.error && <ErrorBox error={stats.error} />}
          {s ? (
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4 lg:grid-cols-6">
              <Stat label="Documenti" value={fmtInt(s.documents)} />
              <Stat label="Chunk" value={fmtInt(s.chunks)} />
              <Stat label="Spazio su disco" value={fmtBytes(s.total_bytes)} />
              <Stat label="di cui indici" value={fmtBytes(s.index_bytes)} />
              <div>
                <div className="text-xs text-muted-foreground">Adapter attivo</div>
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge variant="accent">{s.adapter}</Badge>
                  <Badge variant="outline">{s.embedder}</Badge>
                </div>
              </div>
              <Stat label="Ultimo aggiornamento" value={s.last_updated ? fmtDateTime(s.last_updated) : "-"} />
            </div>
          ) : (
            <Skeleton className="h-16" />
          )}
          {s && (
            <div className="mt-4 flex flex-wrap gap-1.5">
              {Object.entries(s.categories).map(([cat, n]) => (
                <Badge key={cat} variant="outline">
                  {cat} · {n}
                </Badge>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>Documenti</CardTitle>
          </CardHeader>
          <CardContent>{docs.isLoading ? <Skeleton className="h-80" /> : <DataTable columns={columns} data={docs.data ?? []} />}</CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Prova la ricerca</CardTitle>
            <CardDescription>Cosa restituisce l'adapter attivo, con score normalizzato 0..1</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                setSubmitted(q.trim())
              }}
            >
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="es. tempi di rimborso PayPal" />
              <Button type="submit" variant="outline" size="icon" aria-label="Cerca">
                <Search />
              </Button>
            </form>
            {search.isFetching && <Skeleton className="h-32" />}
            {search.data?.map((c) => (
              <div key={c.chunk_id} className="rounded-lg border p-3 text-sm">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="font-medium">{c.title}</span>
                  <Badge variant={c.score >= 0.6 ? "good" : c.score >= 0.35 ? "warn" : "bad"}>{c.score.toFixed(2)}</Badge>
                </div>
                <p className="line-clamp-4 text-xs text-muted-foreground">{c.content}</p>
              </div>
            ))}
            {search.data?.length === 0 && <p className="text-sm text-muted-foreground">Nessun risultato: l'agente rimanderebbe al sito.</p>}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
