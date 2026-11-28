import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'

import { apiRequest, clearSession } from '../api/client'
import { readSession, removeSession, writeSession, type Session } from './session'
import type { User } from './types'

type AuthContextValue = {
  user: User | null
  login: (username: string, password: string) => Promise<User>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(readSession)
  const value = useMemo<AuthContextValue>(() => ({
    user: session?.user ?? null,
    async login(username, password) {
      const form = new URLSearchParams({ username, password })
      const token = await apiRequest<{ access_token: string; token_type: string }>('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: form,
      }, null)
      const user = await apiRequest<User>('/api/auth/me', {}, token.access_token)
      const nextSession = { accessToken: token.access_token, tokenType: token.token_type, user }
      writeSession(nextSession)
      setSession(nextSession)
      return user
    },
    async logout() {
      try { await apiRequest('/api/auth/logout') } finally {
        clearSession()
        removeSession()
        setSession(null)
      }
    },
  }), [session])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}
