import { Link, Outlet, useRouterState } from "@tanstack/react-router"
import { AudioLines, Brain, Database, Gauge, MessagesSquare, Server } from "lucide-react"
import { create } from "zustand"
import { Tabs } from "@/components/ui/misc"
import { cn } from "@/lib/utils"

type Filters = {
  days: number
  /** intervallo personalizzato (YYYY-MM-DD, estremi inclusi): se presente vince su days */
  from: string | null
  to: string | null
  setDays: (d: number) => void
  setRange: (from: string | null, to: string | null) => void
}

export const useAdminFilters = create<Filters>((set) => ({
  days: 7,
  from: null,
  to: null,
  setDays: (days) => set({ days, from: null, to: null }),
  setRange: (from, to) => set({ from, to }),
}))

/** Query string del periodo da aggiungere alle API admin. minDays: per i grafici temporali. */
export function periodQS(f: Pick<Filters, "days" | "from" | "to">, minDays = 1): string {
  if (f.from) return `date_from=${f.from}${f.to ? `&date_to=${f.to}` : ""}`
  return `days=${Math.max(f.days, minDays)}`
}

const today = () => new Date().toLocaleDateString("sv-SE") // YYYY-MM-DD locale

const NAV = [
  { to: "/admin", label: "Panoramica", icon: Gauge },
  { to: "/admin/conversations", label: "Conversazioni", icon: MessagesSquare },
  { to: "/admin/knowledge", label: "Knowledge base", icon: Database },
  { to: "/admin/memories", label: "Memorie", icon: Brain },
  { to: "/admin/providers", label: "Provider LLM", icon: Server },
  { to: "/admin/voice", label: "Voce", icon: AudioLines },
] as const

export function AdminLayout() {
  const path = useRouterState({ select: (s) => s.location.pathname.replace(/\/$/, "") })
  const { days, setDays, from, to, setRange } = useAdminFilters()
  const mode = from ? "custom" : String(days)
  return (
    <div className="mx-auto max-w-7xl px-4 py-5">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <nav className="flex flex-wrap gap-1">
          {NAV.map(({ to, label, icon: Icon }) => (
            <Link
              key={to}
              to={to}
              className={cn(
                "flex items-center gap-2 rounded-md px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground",
                path === to && "bg-muted text-foreground",
              )}
            >
              <Icon className="size-4" /> {label}
            </Link>
          ))}
        </nav>
        <div className="flex flex-wrap items-center gap-2">
          {from && (
            <div className="flex items-center gap-1 text-xs">
              <input type="date" value={from} max={to ?? today()} onChange={(e) => setRange(e.target.value || null, to)} className="h-8 rounded-md border bg-card px-2" aria-label="Dal" />
              <span className="text-muted-foreground">→</span>
              <input type="date" value={to ?? ""} min={from} max={today()} onChange={(e) => setRange(from, e.target.value || null)} className="h-8 rounded-md border bg-card px-2" aria-label="Al" />
            </div>
          )}
          <Tabs
            value={mode}
            onChange={(v) => {
              if (v === "custom") {
                const start = new Date()
                start.setDate(start.getDate() - 3)
                setRange(start.toLocaleDateString("sv-SE"), today())
              } else setDays(Number(v))
            }}
            options={[
              { value: "1", label: "Oggi" },
              { value: "7", label: "7 giorni" },
              { value: "30", label: "30 giorni" },
              { value: "custom", label: "Intervallo" },
            ]}
          />
        </div>
      </div>
      <Outlet />
    </div>
  )
}
