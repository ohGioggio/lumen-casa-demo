import { useQueryClient } from "@tanstack/react-query"
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router"
import { LayoutDashboard, LogOut, MessageSquare, Moon, Phone, Sun } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { useAuth, useUI } from "@/stores/auth"

function NavLink({ to, icon: Icon, label }: { to: string; icon: typeof MessageSquare; label: string }) {
  const path = useRouterState({ select: (s) => s.location.pathname })
  const active = path === to || (to !== "/" && path.startsWith(to))
  return (
    <Link
      to={to}
      className={cn(
        "flex items-center gap-2 rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground",
        active && "bg-muted text-foreground",
      )}
    >
      <Icon className="size-4" />
      {label}
    </Link>
  )
}

export function AppLayout() {
  const { token, role, displayName, logout } = useAuth()
  const { dark, toggleDark } = useUI()
  const navigate = useNavigate()
  const qc = useQueryClient()

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-4">
          <Link to="/" className="flex items-center gap-2 font-semibold tracking-tight">
            <span className="grid size-7 place-items-center rounded-full bg-accent text-accent-foreground shadow-[0_0_18px_-2px_var(--accent)]">✦</span>
            Lumen Casa
            <span className="hidden text-xs font-normal text-muted-foreground sm:inline">assistente AI · demo</span>
          </Link>
          {token && (
            <nav className="flex items-center gap-1">
              <NavLink to="/chat" icon={MessageSquare} label="Chat" />
              <NavLink to="/call" icon={Phone} label="Chiamata" />
              {role === "admin" && <NavLink to="/admin" icon={LayoutDashboard} label="Dashboard" />}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" size="icon" onClick={toggleDark} aria-label="Tema chiaro/scuro">
              {dark ? <Sun /> : <Moon />}
            </Button>
            {token && (
              <>
                <span className="hidden text-sm sm:inline">{displayName}</span>
                <Badge variant={role === "admin" ? "accent" : "outline"}>{role}</Badge>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Cambia utente"
                  onClick={() => {
                    logout()
                    qc.clear()
                    navigate({ to: "/login" })
                  }}
                >
                  <LogOut />
                </Button>
              </>
            )}
          </div>
        </div>
      </header>
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  )
}
