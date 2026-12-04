import { useState } from "react"
import { cn } from "@/lib/utils"

const DAYS = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
const STEPS = 8 // --seq-0 .. --seq-7 (scala sequenziale a una tinta)

/** Heatmap giorno × ora fatta a mano con CSS grid (Recharts non la offre). */
export function Heatmap({ cells }: { cells: { dow: number; hour: number; count: number }[] }) {
  const [hover, setHover] = useState<{ dow: number; hour: number; count: number } | null>(null)
  const max = Math.max(1, ...cells.map((c) => c.count))
  const get = (dow: number, hour: number) => cells.find((c) => c.dow === dow && c.hour === hour)?.count ?? 0
  const step = (n: number) => (n === 0 ? 0 : Math.min(STEPS - 1, 1 + Math.floor((n / max) * (STEPS - 2))))

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-[2.5rem_repeat(24,minmax(0,1fr))] gap-[2px] text-[10px] text-muted-foreground">
        <span />
        {Array.from({ length: 24 }, (_, h) => (
          <span key={h} className="text-center">
            {h % 3 === 0 ? h : ""}
          </span>
        ))}
        {DAYS.map((d, i) => (
          <div key={d} className="contents">
            <span className="flex items-center">{d}</span>
            {Array.from({ length: 24 }, (_, h) => {
              const n = get(i + 1, h)
              return (
                <div
                  key={h}
                  onMouseEnter={() => setHover({ dow: i + 1, hour: h, count: n })}
                  onMouseLeave={() => setHover(null)}
                  className={cn("aspect-square rounded-[3px] ring-ring transition-shadow hover:ring-2")}
                  style={{ background: `var(--seq-${step(n)})` }}
                  aria-label={`${d} ore ${h}: ${n} conversazioni`}
                />
              )
            })}
          </div>
        ))}
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span className="h-4">
          {hover ? (
            <>
              <b className="text-foreground">{DAYS[hover.dow - 1]} {String(hover.hour).padStart(2, "0")}:00</b> · {hover.count} conversazioni
            </>
          ) : (
            "Passa sopra una cella"
          )}
        </span>
        <span className="flex items-center gap-1">
          0
          {Array.from({ length: STEPS }, (_, s) => (
            <span key={s} className="size-3 rounded-[2px]" style={{ background: `var(--seq-${s})` }} />
          ))}
          {max}
        </span>
      </div>
    </div>
  )
}
