import { create } from "zustand"
import { persist } from "zustand/middleware"
import type { Role } from "@/lib/schemas"

type AuthState = {
  token: string | null
  userId: string | null
  role: Role | null
  displayName: string | null
  login: (p: { token: string; userId: string; role: Role; displayName: string }) => void
  logout: () => void
}

// Il ruolo qui serve SOLO per la UI (menu, redirect). Il backend lo verifica dal JWT a ogni chiamata.
export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      userId: null,
      role: null,
      displayName: null,
      login: ({ token, userId, role, displayName }) => set({ token, userId, role, displayName }),
      logout: () => set({ token: null, userId: null, role: null, displayName: null }),
    }),
    { name: "demo-auth" },
  ),
)

type UIState = { dark: boolean; toggleDark: () => void }

export const useUI = create<UIState>()(
  persist(
    (set) => ({
      dark: false,
      toggleDark: () =>
        set((s) => {
          document.documentElement.classList.toggle("dark", !s.dark)
          return { dark: !s.dark }
        }),
    }),
    {
      name: "demo-ui",
      onRehydrateStorage: () => (s) => document.documentElement.classList.toggle("dark", !!s?.dark),
    },
  ),
)
