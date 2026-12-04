import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { ShieldCheck, User } from "lucide-react"
import { z } from "zod"
import { Card } from "@/components/ui/card"
import { ErrorBox, Skeleton } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { DemoUser, TokenOut } from "@/lib/schemas"
import { useAuth } from "@/stores/auth"

export function LoginPage() {
  const login = useAuth((s) => s.login)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const users = useQuery({ queryKey: ["demo-users"], queryFn: () => api("/api/auth/demo-users", z.array(DemoUser)) })
  const mut = useMutation({
    mutationFn: (userId: string) => api("/api/auth/demo-login", TokenOut, { method: "POST", json: { user_id: userId } }),
    onSuccess: (t) => {
      qc.clear()
      login({ token: t.access_token, userId: t.user_id, role: t.role, displayName: t.display_name })
      navigate({ to: t.role === "admin" ? "/admin" : "/chat" })
    },
  })

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-6 px-4 py-16">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Scegli con chi entrare</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Switch finto della demo: genera un token firmato con il ruolo. Il backend controlla il ruolo su ogni richiesta, quindi un
          cliente non può aprire le API della dashboard nemmeno chiamandole a mano.
        </p>
      </div>
      {users.isLoading && <Skeleton className="h-40" />}
      {users.error && <ErrorBox error={users.error} />}
      {mut.error && <ErrorBox error={mut.error} />}
      <div className="grid gap-3">
        {users.data?.map((u) => (
          <Card key={u.user_id} className="transition-colors hover:border-ring">
            <button
              onClick={() => mut.mutate(u.user_id)}
              disabled={mut.isPending}
              className="flex w-full items-center gap-4 p-4 text-left cursor-pointer"
            >
              <span className="grid size-10 place-items-center rounded-full bg-muted">
                {u.role === "admin" ? <ShieldCheck className="size-5" /> : <User className="size-5" />}
              </span>
              <span className="flex-1">
                <span className="block font-medium">{u.display_name}</span>
                <span className="text-xs text-muted-foreground">
                  {u.role === "admin" ? "Admin: dashboard, metriche, provider LLM" : "Cliente: chat e chiamata con l'assistente"}
                </span>
              </span>
              <span className="font-mono text-xs text-muted-foreground">{u.user_id}</span>
            </button>
          </Card>
        ))}
      </div>
    </div>
  )
}
