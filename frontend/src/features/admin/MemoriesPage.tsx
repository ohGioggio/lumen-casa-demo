import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Trash2 } from "lucide-react"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { EmptyState, ErrorBox, Skeleton } from "@/components/ui/misc"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { MemoryOverview } from "@/lib/schemas"

export function MemoriesPage() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ["admin-memories"], queryFn: () => api("/api/admin/memories", MemoryOverview) })
  const del = useMutation({
    mutationFn: (userId: string) => api(`/api/admin/memories/${encodeURIComponent(userId)}`, z.object({ deleted: z.number() }), { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-memories"] }),
  })
  const total = q.data?.reduce((n, r) => n + r.count, 0) ?? 0

  return (
    <Card>
      <CardHeader>
        <CardTitle>Memorie a lungo termine</CardTitle>
        <CardDescription>
          Fatti che l'assistente ricorda per cliente (LangGraph Store su Postgres). {q.data ? `${q.data.length} clienti, ${total} fatti.` : ""} I clienti
          possono vederle e cancellarle dalla chat.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {q.error && <ErrorBox error={q.error} />}
        {q.isLoading && <Skeleton className="h-40" />}
        {q.data?.length === 0 && <EmptyState title="Nessuna memoria salvata">Si riempie quando i clienti scrivono preferenze o prodotti che possiedono.</EmptyState>}
        {!!q.data?.length && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Cliente</TableHead>
                <TableHead>Fatti</TableHead>
                <TableHead className="text-right">Azioni</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((r) => (
                <TableRow key={r.user_id}>
                  <TableCell className="align-top">
                    <span className="font-mono text-xs">{r.customer}</span>
                    <Badge variant="outline" className="ml-2">
                      {r.count}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <ul className="space-y-1">
                      {r.facts.map((f, i) => (
                        <li key={i} className="text-sm">
                          {f}
                        </li>
                      ))}
                    </ul>
                  </TableCell>
                  <TableCell className="text-right align-top">
                    <Button variant="ghost" size="sm" onClick={() => del.mutate(r.user_id)} disabled={del.isPending}>
                      <Trash2 /> Cancella
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
