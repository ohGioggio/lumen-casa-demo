import { createRootRouteWithContext, createRoute, createRouter, redirect } from "@tanstack/react-router"
import type { QueryClient } from "@tanstack/react-query"
import { AppLayout } from "@/features/AppLayout"
import { LoginPage } from "@/features/auth/LoginPage"
import { ChatPage } from "@/features/chat/ChatPage"
import { CallPage } from "@/features/call/CallPage"
import { AdminLayout } from "@/features/admin/AdminLayout"
import { OverviewPage } from "@/features/admin/OverviewPage"
import { ConversationsPage } from "@/features/admin/ConversationsPage"
import { KnowledgePage } from "@/features/admin/KnowledgePage"
import { MemoriesPage } from "@/features/admin/MemoriesPage"
import { ProvidersPage } from "@/features/admin/ProvidersPage"
import { VoicePage } from "@/features/admin/VoicePage"
import { useAuth } from "@/stores/auth"

type RouterContext = { queryClient: QueryClient }

// Guard di navigazione: comodità UX. La sicurezza vera è il 401/403 del backend.
const requireAuth = () => {
  if (!useAuth.getState().token) throw redirect({ to: "/login" })
}
const requireAdmin = () => {
  requireAuth()
  if (useAuth.getState().role !== "admin") throw redirect({ to: "/chat" })
}

const rootRoute = createRootRouteWithContext<RouterContext>()({ component: AppLayout })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  beforeLoad: () => {
    const { token, role } = useAuth.getState()
    throw redirect({ to: !token ? "/login" : role === "admin" ? "/admin" : "/chat" })
  },
})
const loginRoute = createRoute({ getParentRoute: () => rootRoute, path: "/login", component: LoginPage })
const chatRoute = createRoute({ getParentRoute: () => rootRoute, path: "/chat", beforeLoad: requireAuth, component: ChatPage })
const callRoute = createRoute({ getParentRoute: () => rootRoute, path: "/call", beforeLoad: requireAuth, component: CallPage })

const adminRoute = createRoute({ getParentRoute: () => rootRoute, path: "/admin", beforeLoad: requireAdmin, component: AdminLayout })
const adminIndex = createRoute({ getParentRoute: () => adminRoute, path: "/", component: OverviewPage })
const adminConversations = createRoute({ getParentRoute: () => adminRoute, path: "/conversations", component: ConversationsPage })
const adminKnowledge = createRoute({ getParentRoute: () => adminRoute, path: "/knowledge", component: KnowledgePage })
const adminMemories = createRoute({ getParentRoute: () => adminRoute, path: "/memories", component: MemoriesPage })
const adminProviders = createRoute({ getParentRoute: () => adminRoute, path: "/providers", component: ProvidersPage })
const adminVoice = createRoute({ getParentRoute: () => adminRoute, path: "/voice", component: VoicePage })

const routeTree = rootRoute.addChildren([
  indexRoute,
  loginRoute,
  chatRoute,
  callRoute,
  adminRoute.addChildren([adminIndex, adminConversations, adminKnowledge, adminMemories, adminProviders, adminVoice]),
])

export function makeRouter(queryClient: QueryClient) {
  return createRouter({ routeTree, context: { queryClient }, defaultPreload: "intent" })
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof makeRouter>
  }
}
