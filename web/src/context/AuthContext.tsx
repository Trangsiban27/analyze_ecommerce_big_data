import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { apiClient } from '../api/client'
import { COMMERCE, commerceApi, logoutCommerce } from '../api/commerce'
import {
  AUTH_STORAGE_KEY,
  THEME_STORAGE_KEY,
  applyDocumentTheme,
  persistAuthSession,
  readStoredSession,
  readStoredTheme,
  type StoredAuthSession,
  type ThemeChoice,
} from '../lib/auth'
import type { AuthTokenResponse, PortalTarget } from '../types/api'
import { AuthReactContext, type AuthContextValue } from './authContextValue'

function toStoredSession(res: Pick<AuthTokenResponse, 'portal' | 'user' | 'expires_in'> & { access_token?: string }, remember: boolean): StoredAuthSession {
  return {
    accessToken: res.access_token ?? '',
    expiresAtMs: Date.now() + res.expires_in * 1000,
    portal: res.portal,
    remember,
    user: res.user,
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<StoredAuthSession | null>(() => COMMERCE ? null : readStoredSession())
  const [isHydrating, setIsHydrating] = useState<boolean>(() => COMMERCE || Boolean(readStoredSession()))
  const [theme, setThemeState] = useState<ThemeChoice>(() => readStoredTheme())

  const setTheme = useCallback((next: ThemeChoice) => {
    setThemeState(next)
    applyDocumentTheme(next)
  }, [])

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => {
      const next: ThemeChoice = prev === 'dark' ? 'light' : 'dark'
      applyDocumentTheme(next)
      return next
    })
  }, [])

  useEffect(() => {
    applyDocumentTheme(theme)
  }, [theme])

  useEffect(() => {
    if (COMMERCE) {
      let cancelled = false
      commerceApi.session().then((response) => {
        if (!cancelled) setSession({
          accessToken: '', expiresAtMs: response.expires_at * 1000,
          portal: response.user.role === 'ADMIN' ? 'admin' : 'shop', remember: false, user: response.user,
        })
      }).catch(() => {
        if (!cancelled) setSession(null)
      }).finally(() => {
        if (!cancelled) setIsHydrating(false)
      })
      return () => { cancelled = true }
    }
    const current = readStoredSession()
    if (!current) return

    let cancelled = false
    apiClient
      .authMe(current.accessToken)
      .then((res) => {
        if (cancelled) return
        const refreshed: StoredAuthSession = {
          ...current,
          user: res.user,
        }
        setSession(refreshed)
        persistAuthSession(refreshed)
      })
      .catch((err) => {
        if (cancelled) return
        if (err && typeof err === 'object' && 'status' in err && err.status === 401) {
          setSession(null)
          persistAuthSession(null)
        }
      })
      .finally(() => {
        if (!cancelled) setIsHydrating(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === THEME_STORAGE_KEY) {
        const next = readStoredTheme()
        setThemeState(next)
        applyDocumentTheme(next)
      }
      if (!COMMERCE && e.key === AUTH_STORAGE_KEY) {
        setSession(readStoredSession())
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const loginWithPassword = useCallback(
    async (params: {
      email: string
      password: string
      portal: PortalTarget
      remember: boolean
    }) => {
      if (COMMERCE) {
        const result = await commerceApi.login(params)
        setSession(toStoredSession(result, params.remember))
        return result
      }
      const res = await apiClient.authLogin(params)
      const next = toStoredSession(res, params.remember)
      setSession(next)
      persistAuthSession(next)
      return res
    },
    [],
  )

  const logout = useCallback(async () => {
    if (COMMERCE) {
      await logoutCommerce()
      setSession(null)
      return
    }
    const token = session?.accessToken
    setSession(null)
    persistAuthSession(null)
    try {
      await apiClient.authLogout(token)
    } catch {
      /* stateless client logout already cleared local token */
    }
  }, [session?.accessToken])

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      isHydrating,
      theme,
      setTheme,
      toggleTheme,
      loginWithPassword,
      logout,
    }),
    [session, isHydrating, theme, setTheme, toggleTheme, loginWithPassword, logout],
  )

  return <AuthReactContext.Provider value={value}>{children}</AuthReactContext.Provider>
}
