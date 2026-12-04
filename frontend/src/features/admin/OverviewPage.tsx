import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ChartContainer, ChartLegend, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart"
import { ErrorBox, Skeleton, Tabs } from "@/components/ui/misc"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { DailyPoint, HeatCell, Intent, Latency, Overview, Topics } from "@/lib/schemas"
import { fmtDay, fmtInt, fmtMs, fmtPct } from "@/lib/utils"
import { periodQS, useAdminFilters } from "./AdminLayout"
import { AnalyticsBox } from "./AnalyticsBox"
import { Heatmap } from "./Heatmap"

const volumeConfig: ChartConfig = {
  chat: { label: "Chat", color: "var(--chart-1)" },
  voice: { label: "Voce", color: "var(--chart-2)" },
}
const latencyConfig: ChartConfig = {
  p50: { label: "p50", color: "var(--chart-1)" },
  p95: { label: "p95", color: "var(--chart-2)" },
}
const topicConfig: ChartConfig = { count: { label: "Conversazioni", color: "var(--chart-1)" } }

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className="mt-1 text-2xl font-semibold tabular-nums tracking-tight">{value}</div>
        {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  )
}

export function OverviewPage() {
  const days = useAdminFilters((s) => s.days)
  const from = useAdminFilters((s) => s.from)
  const to = useAdminFilters((s) => s.to)
  const qs = periodQS({ days, from, to })
  // i grafici temporali mostrano almeno 7 giorni se il filtro è "oggi"; con un intervallo usano quello esatto
  const chartQs = periodQS({ days, from, to }, 7)
  const chartLabel = from ? "Periodo selezionato" : `Ultimi ${Math.max(days, 7)} giorni`
  const overview = useQuery({ queryKey: ["overview", qs], queryFn: () => api(`/api/admin/overview?${qs}`, Overview) })
  const daily = useQuery({ queryKey: ["daily", chartQs], queryFn: () => api(`/api/admin/metrics/daily?${chartQs}`, z.array(DailyPoint)) })
  const heat = useQuery({ queryKey: ["heatmap", chartQs], queryFn: () => api(`/api/admin/metrics/heatmap?${chartQs}`, z.array(HeatCell)) })
  const topics = useQuery({ queryKey: ["topics", qs], queryFn: () => api(`/api/admin/metrics/topics?${qs}`, Topics) })
  const intents = useQuery({ queryKey: ["intents", qs], queryFn: () => api(`/api/admin/metrics/intents?${qs}`, z.array(Intent)) })
  const latency = useQuery({ queryKey: ["latency", chartQs], queryFn: () => api(`/api/admin/metrics/latency?${chartQs}`, Latency) })
  const [latChannel, setLatChannel] = useState<"web" | "voice" | "terminal">("web")

  if (overview.error) return <ErrorBox error={overview.error} />
  const o = overview.data

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {o ? (
          <>
            <Kpi
              label="Conversazioni"
              value={fmtInt(o.conversations)}
              hint={`${fmtInt(o.by_channel.voice ?? 0)} voce · ${fmtInt((o.by_channel.web ?? 0) + (o.by_channel.terminal ?? 0))} chat`}
            />
            <Kpi label="Risolte" value={fmtPct(o.resolved_pct)} hint="secondo il classificatore" />
            <Kpi label="Rimandate al sito" value={fmtPct(o.redirected_pct)} hint={`la KB non bastava · ${fmtInt(o.blocked_off_topic)} fuori tema bloccate`} />
            <Kpi label="Fondatezza media" value={o.avg_groundedness.toLocaleString("it-IT", { maximumFractionDigits: 2 })} hint="risposte supportate dalle fonti" />
            <Kpi label="Latenza turno" value={fmtMs(o.avg_turn_ms)} hint={`p95 ${fmtMs(o.p95_turn_ms)}`} />
            <Kpi label="Token" value={fmtInt(o.tokens_in + o.tokens_out)} hint={`${fmtInt(o.users)} clienti unici`} />
          </>
        ) : (
          Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-24" />)
        )}
      </div>

      <AnalyticsBox />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Conversazioni al giorno</CardTitle>
              <CardDescription>{chartLabel}, per canale</CardDescription>
            </div>
            <ChartLegend config={volumeConfig} />
          </CardHeader>
          <CardContent>
            <ChartContainer config={volumeConfig}>
              <ResponsiveContainer>
                <BarChart data={daily.data ?? []} margin={{ left: -16, right: 4 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="day" tickLine={false} axisLine={false} tickFormatter={fmtDay} minTickGap={24} />
                  <YAxis tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip cursor={{ fill: "var(--muted)" }} content={(p) => <ChartTooltipContent {...(p as object)} config={volumeConfig} labelFormatter={(l) => fmtDay(String(l))} />} />
                  <Bar dataKey="chat" stackId="a" fill="var(--color-chat)" stroke="var(--card)" strokeWidth={1} />
                  <Bar dataKey="voice" stackId="a" fill="var(--color-voice)" stroke="var(--card)" strokeWidth={1} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Quando chiedono</CardTitle>
            <CardDescription>Conversazioni per giorno e ora (Europe/Rome) · {chartLabel.toLowerCase()}</CardDescription>
          </CardHeader>
          <CardContent>{heat.data ? <Heatmap cells={heat.data} /> : <Skeleton className="h-56" />}</CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Temi più richiesti</CardTitle>
            <CardDescription>Con la quota rimandata al sito: dove la knowledge base è più debole</CardDescription>
          </CardHeader>
          <CardContent>
            <ChartContainer config={topicConfig} className="h-72">
              <ResponsiveContainer>
                <BarChart data={topics.data ?? []} layout="vertical" margin={{ left: 8, right: 16 }}>
                  <CartesianGrid horizontal={false} />
                  <XAxis type="number" tickLine={false} axisLine={false} allowDecimals={false} />
                  <YAxis type="category" dataKey="topic" tickLine={false} axisLine={false} width={150} />
                  <Tooltip
                    cursor={{ fill: "var(--muted)" }}
                    content={(p) => {
                      const row = (p as unknown as { payload?: readonly { payload: z.infer<typeof Topics>[number] }[] }).payload?.[0]?.payload
                      return (
                        <div>
                          <ChartTooltipContent {...(p as object)} config={topicConfig} />
                          {row && (
                            <div className="mt-1 rounded-md border bg-card px-3 py-1.5 text-xs shadow-md">
                              Risolte {fmtPct(row.resolved_pct)} · rimandate {fmtPct(row.redirected_pct)}
                            </div>
                          )}
                        </div>
                      )
                    }}
                  />
                  <Bar dataKey="count" fill="var(--color-count)" radius={[0, 4, 4, 0]} barSize={16} />
                </BarChart>
              </ResponsiveContainer>
            </ChartContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Latenza per turno</CardTitle>
              <CardDescription>Dal messaggio alla risposta completa</CardDescription>
            </div>
            <Tabs
              value={latChannel}
              onChange={setLatChannel}
              options={[
                { value: "web", label: "Web" },
                { value: "voice", label: "Voce" },
                { value: "terminal", label: "Terminale" },
              ]}
            />
          </CardHeader>
          <CardContent className="space-y-2">
            <ChartLegend config={latencyConfig} />
            <ChartContainer config={latencyConfig} className="h-60">
              <ResponsiveContainer>
                <LineChart data={(latency.data?.daily ?? []).filter((d) => d.channel === latChannel)} margin={{ left: -8, right: 8 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="day" tickLine={false} axisLine={false} tickFormatter={fmtDay} minTickGap={24} />
                  <YAxis tickLine={false} axisLine={false} tickFormatter={(v) => fmtMs(v)} width={56} />
                  <Tooltip content={(p) => <ChartTooltipContent {...(p as object)} config={latencyConfig} valueFormatter={(v) => fmtMs(Number(v))} labelFormatter={(l) => fmtDay(String(l))} />} />
                  <Line dataKey="p50" stroke="var(--color-p50)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                  <Line dataKey="p95" stroke="var(--color-p95)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            </ChartContainer>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Cosa chiedono</CardTitle>
            <CardDescription>Intenti sintetici estratti dal classificatore, senza dati personali</CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Richiesta</TableHead>
                  <TableHead>Tema</TableHead>
                  <TableHead className="text-right">Volte</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {intents.data?.map((r, i) => (
                  <TableRow key={i}>
                    <TableCell className="first-letter:uppercase">{r.intent}</TableCell>
                    <TableCell>
                      <Badge variant="outline">{r.topic}</Badge>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{r.count}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Step più lenti</CardTitle>
            <CardDescription>Dagli span dell'osservabilità custom</CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Step</TableHead>
                  <TableHead className="text-right">Chiamate</TableHead>
                  <TableHead className="text-right">p50</TableHead>
                  <TableHead className="text-right">p95</TableHead>
                  <TableHead className="text-right">Errori</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {latency.data?.by_step.slice(0, 8).map((r) => (
                  <TableRow key={`${r.kind}-${r.name}`}>
                    <TableCell>
                      <Badge variant="outline" className="mr-2">
                        {r.kind}
                      </Badge>
                      <span className="font-mono text-xs">{r.name}</span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(r.calls)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMs(r.p50)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtMs(r.p95)}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.errors}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
