import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { CheckCircle2, KeyRound, Loader2, Plug, Plus, Star, Trash2, XCircle } from "lucide-react"
import { useState } from "react"
import { z } from "zod"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input, Label, Select } from "@/components/ui/input"
import { ErrorBox, Skeleton } from "@/components/ui/misc"
import { api, apiVoid } from "@/lib/api"
import { Provider, ProviderForm } from "@/lib/schemas"
import { fmtDateTime } from "@/lib/utils"

const TestResult = z.object({ ok: z.boolean(), latency_ms: z.number().optional(), reply: z.string().optional(), error: z.string().optional() })

const EMPTY: ProviderForm = { name: "", kind: "openai_compatible", base_url: "", model: "", api_key: "", temperature: 0.2, is_default: false }

const PRESETS: { label: string; base_url: string; model: string }[] = [
  { label: "Ollama (locale)", base_url: "http://localhost:11434/v1", model: "qwen3:8b" },
  { label: "LM Studio (locale)", base_url: "http://localhost:1234/v1", model: "local-model" },
  { label: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  { label: "Groq", base_url: "https://api.groq.com/openai/v1", model: "llama-3.3-70b-versatile" },
  { label: "OpenRouter", base_url: "https://openrouter.ai/api/v1", model: "openai/gpt-4o-mini" },
]

export function ProvidersPage() {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ["providers"], queryFn: () => api("/api/admin/llm-providers", z.array(Provider)) })
  const refresh = () => qc.invalidateQueries({ queryKey: ["providers"] })
  const [form, setForm] = useState<ProviderForm>(EMPTY)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [tests, setTests] = useState<Record<string, z.infer<typeof TestResult> | "loading">>({})
  const [rotating, setRotating] = useState<string | null>(null)
  const [newKey, setNewKey] = useState("")

  const create = useMutation({
    mutationFn: (f: ProviderForm) =>
      api("/api/admin/llm-providers", Provider, {
        method: "POST",
        json: { ...f, base_url: f.base_url || null, api_key: f.api_key || null },
      }),
    onSuccess: () => {
      setForm(EMPTY)
      refresh()
    },
  })
  const makeDefault = useMutation({ mutationFn: (id: string) => api(`/api/admin/llm-providers/${id}/default`, Provider, { method: "POST" }), onSuccess: refresh })
  const remove = useMutation({ mutationFn: (id: string) => apiVoid(`/api/admin/llm-providers/${id}`, { method: "DELETE" }), onSuccess: refresh })
  const rotate = useMutation({
    mutationFn: ({ id, key }: { id: string; key: string }) => api(`/api/admin/llm-providers/${id}`, Provider, { method: "PATCH", json: { api_key: key } }),
    onSuccess: () => {
      setRotating(null)
      setNewKey("")
      refresh()
    },
  })

  async function test(id: string) {
    setTests((t) => ({ ...t, [id]: "loading" }))
    const r = await api(`/api/admin/llm-providers/${id}/test`, TestResult, { method: "POST" }).catch((e) => ({ ok: false, error: String(e.message) }))
    setTests((t) => ({ ...t, [id]: r }))
  }

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const parsed = ProviderForm.safeParse(form)
    if (!parsed.success) {
      setErrors(Object.fromEntries(parsed.error.issues.map((i) => [String(i.path[0]), i.message])))
      return
    }
    setErrors({})
    create.mutate(parsed.data)
  }

  const set = <K extends keyof ProviderForm>(k: K, v: ProviderForm[K]) => setForm((f) => ({ ...f, [k]: v }))

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
      <Card>
        <CardHeader>
          <CardTitle>Provider LLM</CardTitle>
          <CardDescription>
            Qualsiasi endpoint OpenAI-compatible. Le API key sono cifrate nel database e non vengono mai restituite: vedi solo le ultime 4 cifre.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {list.error && <ErrorBox error={list.error} />}
          {list.isLoading && <Skeleton className="h-40" />}
          {list.data?.map((p) => {
            const t = tests[p.id]
            return (
              <div key={p.id} className="rounded-lg border p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2 font-medium">
                      {p.name}
                      {p.is_default && (
                        <Badge variant="accent">
                          <Star className="size-3" /> default
                        </Badge>
                      )}
                      <Badge variant="outline">{p.kind}</Badge>
                    </div>
                    <div className="mt-1 font-mono text-xs text-muted-foreground">
                      {p.model}
                      {p.base_url && ` · ${p.base_url}`}
                    </div>
                    <div className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                      <KeyRound className="size-3" /> {p.has_api_key ? p.api_key_hint : "nessuna key"} · aggiornato {fmtDateTime(p.updated_at)}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Button variant="outline" size="sm" onClick={() => test(p.id)}>
                      {t === "loading" ? <Loader2 className="animate-spin" /> : <Plug />} Prova
                    </Button>
                    {p.kind !== "mock" && (
                      <Button variant="outline" size="sm" onClick={() => setRotating(rotating === p.id ? null : p.id)}>
                        <KeyRound /> Key
                      </Button>
                    )}
                    {!p.is_default && (
                      <>
                        <Button variant="outline" size="sm" onClick={() => makeDefault.mutate(p.id)}>
                          <Star /> Default
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => remove.mutate(p.id)} aria-label="Elimina">
                          <Trash2 />
                        </Button>
                      </>
                    )}
                  </div>
                </div>
                {rotating === p.id && (
                  <form
                    className="mt-3 flex gap-2"
                    onSubmit={(e) => {
                      e.preventDefault()
                      rotate.mutate({ id: p.id, key: newKey })
                    }}
                  >
                    <Input type="password" autoComplete="off" value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="Nuova API key (vuota = rimuovi)" />
                    <Button type="submit" size="sm" disabled={rotate.isPending}>
                      Salva
                    </Button>
                  </form>
                )}
                {t && t !== "loading" && (
                  <div className="mt-3 flex items-center gap-2 text-xs">
                    {t.ok ? (
                      <>
                        <CheckCircle2 className="size-4 text-emerald-600" /> Risponde in {t.latency_ms} ms: <span className="font-mono">{t.reply}</span>
                      </>
                    ) : (
                      <>
                        <XCircle className="size-4 text-destructive" /> {t.error}
                      </>
                    )}
                  </div>
                )}
              </div>
            )
          })}
          {(makeDefault.error || remove.error || rotate.error) && <ErrorBox error={makeDefault.error ?? remove.error ?? rotate.error} />}
        </CardContent>
      </Card>

      <Card className="h-fit">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Plus className="size-4" /> Aggiungi provider
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map((p) => (
                <button
                  type="button"
                  key={p.label}
                  onClick={() => setForm((f) => ({ ...f, name: f.name || p.label, base_url: p.base_url, model: p.model, kind: "openai_compatible" }))}
                  className="rounded-full border px-2.5 py-0.5 text-xs hover:bg-muted cursor-pointer"
                >
                  {p.label}
                </button>
              ))}
            </div>
            <Field label="Nome" error={errors.name}>
              <Input value={form.name} onChange={(e) => set("name", e.target.value)} />
            </Field>
            <Field label="Tipo">
              <Select value={form.kind} onChange={(e) => set("kind", e.target.value as ProviderForm["kind"])} className="w-full">
                <option value="openai_compatible">OpenAI-compatible</option>
                <option value="mock">Mock offline (test)</option>
              </Select>
            </Field>
            {form.kind === "openai_compatible" && (
              <>
                <Field label="Base URL" error={errors.base_url}>
                  <Input value={form.base_url} onChange={(e) => set("base_url", e.target.value)} placeholder="https://…/v1" />
                </Field>
                <Field label="API key (write-only)">
                  <Input type="password" autoComplete="off" value={form.api_key} onChange={(e) => set("api_key", e.target.value)} placeholder="Facoltativa per modelli locali" />
                </Field>
              </>
            )}
            <Field label="Modello" error={errors.model}>
              <Input value={form.model} onChange={(e) => set("model", e.target.value)} placeholder="es. gpt-4o-mini" />
            </Field>
            <Field label={`Temperatura: ${form.temperature}`}>
              <input type="range" min={0} max={1.5} step={0.1} value={form.temperature} onChange={(e) => set("temperature", Number(e.target.value))} className="w-full accent-[var(--accent)]" />
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.is_default} onChange={(e) => set("is_default", e.target.checked)} /> Usa come default
            </label>
            {create.error && <ErrorBox error={create.error} />}
            <Button type="submit" className="w-full" disabled={create.isPending}>
              {create.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Aggiungi
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

function Field({ label, error, children }: { label: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <Label>{label}</Label>
      {children}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  )
}
