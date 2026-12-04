import { useMutation } from "@tanstack/react-query"
import { Loader2, Sparkles } from "lucide-react"
import { useState } from "react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { ErrorBox } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { AnalyticsAnswer } from "@/lib/schemas"

const PRESETS = [
  "Fammi un recap di oggi",
  "Recap degli ultimi 4 giorni",
  "Com'è andata l'ultima chiamata?",
  "Ci sono chiamate dal numero 347 123 4567?",
  "Quali temi chiedono di più e dove rimandiamo spesso al sito?",
  "In che orari abbiamo più chiamate?",
]

export function AnalyticsBox() {
  const [q, setQ] = useState("")
  const ask = useMutation({
    mutationFn: (question: string) => api("/api/admin/analytics/ask", AnalyticsAnswer, { method: "POST", json: { question } }),
  })
  const submit = (question: string) => {
    if (question.trim().length < 3) return
    setQ(question)
    ask.mutate(question)
  }
  return (
    <Card className="border-accent/60 bg-gradient-to-br from-accent/10 to-transparent">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Sparkles className="size-4" /> Chiedi all'agente analytics
        </CardTitle>
        <p className="text-xs text-muted-foreground">Legge solo metriche aggregate e anonime, mai i testi dei clienti.</p>
      </CardHeader>
      <CardContent className="space-y-3">
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            submit(q)
          }}
        >
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Es. fammi un recap degli ultimi 7 giorni" />
          <Button type="submit" disabled={ask.isPending}>
            {ask.isPending ? <Loader2 className="animate-spin" /> : "Chiedi"}
          </Button>
        </form>
        <div className="flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button key={p} onClick={() => submit(p)} className="rounded-full border bg-card px-2.5 py-0.5 text-xs hover:bg-muted cursor-pointer">
              {p}
            </button>
          ))}
        </div>
        {ask.error && <ErrorBox error={ask.error} />}
        {ask.data && (
          <div className="rounded-lg border bg-card p-4 text-sm">
            <div className="prose-chat">
              <Markdown remarkPlugins={[remarkGfm]}>{ask.data.answer}</Markdown>
            </div>
            <div className="mt-3 flex flex-wrap gap-1">
              {ask.data.tools_used.map((t, i) => (
                <Badge key={i} variant="outline" className="font-mono">
                  {t}
                </Badge>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
