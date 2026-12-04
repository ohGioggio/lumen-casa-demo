import type * as React from "react"
import { cn } from "@/lib/utils"

/**
 * Versione compatta del componente chart di shadcn/ui: Recharts dentro, token del tema fuori.
 * config: chiave della serie -> etichetta + colore (CSS var), usato da tooltip e legenda.
 */
export type ChartConfig = Record<string, { label: string; color: string }>

export function ChartContainer({ config, className, children }: { config: ChartConfig; className?: string; children: React.ReactNode }) {
  const vars = Object.fromEntries(Object.entries(config).map(([k, v]) => [`--color-${k}`, v.color])) as React.CSSProperties
  return (
    <div
      style={vars}
      className={cn(
        "h-64 w-full text-xs [&_.recharts-cartesian-axis-tick_text]:fill-muted-foreground [&_.recharts-cartesian-grid_line]:stroke-border/70 [&_.recharts-surface]:outline-none",
        className,
      )}
    >
      {children}
    </div>
  )
}

type TooltipPayload = { dataKey?: string | number; name?: string; value?: number | string; color?: string }

export function ChartTooltipContent({
  active,
  payload,
  label,
  config,
  valueFormatter = (v) => String(v),
  labelFormatter,
}: {
  active?: boolean
  payload?: TooltipPayload[]
  label?: string | number
  config: ChartConfig
  valueFormatter?: (v: number | string) => string
  labelFormatter?: (l: string | number) => string
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="min-w-36 rounded-lg border bg-card px-3 py-2 text-xs shadow-md">
      {label !== undefined && <div className="mb-1 font-medium">{labelFormatter ? labelFormatter(label) : label}</div>}
      <div className="grid gap-1">
        {payload.map((p) => {
          const key = String(p.dataKey ?? p.name)
          const item = config[key]
          return (
            <div key={key} className="flex items-center justify-between gap-4">
              <span className="flex items-center gap-1.5 text-muted-foreground">
                <span className="size-2.5 rounded-[3px]" style={{ background: item?.color ?? p.color }} />
                {item?.label ?? key}
              </span>
              <span className="font-mono font-medium tabular-nums">{p.value !== undefined ? valueFormatter(p.value) : "-"}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export function ChartLegend({ config, keys }: { config: ChartConfig; keys?: string[] }) {
  return (
    <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
      {(keys ?? Object.keys(config)).map((k) => (
        <span key={k} className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-[3px]" style={{ background: config[k].color }} />
          {config[k].label}
        </span>
      ))}
    </div>
  )
}
