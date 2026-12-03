// Sign-in for the whole app. The server decides who you are from the token;
// pages never send an employee id of their own.
//
// AUTH_MODE on the server picks the method:
//   simple   -> login ID + PIN, token from /api/auth/login (kept in localStorage)
//   firebase -> Firebase Auth email/password; the Firebase ID token is sent as the bearer
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export interface User {
  id: number
  name: string
  role: 'employee' | 'manager'
}
type Mode = 'simple' | 'firebase'

const TOKEN_KEY = 'kaam-token'
let currentToken: string | null = localStorage.getItem(TOKEN_KEY)
let firebaseToken: (() => Promise<string | null>) | null = null
const SIGNED_OUT = 'kaam-signed-out'

async function bearer(): Promise<string | null> {
  if (firebaseToken) currentToken = await firebaseToken() // refreshed by Firebase when needed
  return currentToken
}

/** fetch() for /api with the sign-in attached. A 401 signs you out. */
export async function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const token = await bearer()
  const headers = new Headers(init.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const r = await fetch(input, { ...init, headers })
  if (r.status === 401 && !input.startsWith('/api/auth/login')) window.dispatchEvent(new Event(SIGNED_OUT))
  return r
}

/** For things that can't carry headers: live feed, bill images, the voice socket. */
export function withToken(url: string): string {
  if (!currentToken) return url
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(currentToken)}`
}

interface AuthState {
  status: 'loading' | 'signed-out' | 'signed-in'
  mode: Mode
  user: User | null
  loginWithPin: (loginId: string, pin: string) => Promise<void>
  loginWithEmail: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthState['status']>('loading')
  const [mode, setMode] = useState<Mode>('simple')
  const [user, setUser] = useState<User | null>(null)

  const loadMe = useCallback(async () => {
    const r = await apiFetch('/api/auth/me')
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? 'Please sign in.')
    setUser(await r.json())
    setStatus('signed-in')
  }, [])

  const clear = useCallback(() => {
    currentToken = null
    localStorage.removeItem(TOKEN_KEY)
    setUser(null)
    setStatus('signed-out')
  }, [])

  useEffect(() => {
    let unsubscribe: (() => void) | undefined
    ;(async () => {
      const cfg = await fetch('/api/auth/config').then((r) => r.json()).catch(() => ({ mode: 'simple' }))
      setMode(cfg.mode)
      if (cfg.mode === 'firebase') {
        const fb = await import('./firebase')
        firebaseToken = fb.idToken
        unsubscribe = fb.onSignedIn(async (signedIn) => {
          if (!signedIn) return clear()
          currentToken = await fb.idToken()
          await loadMe().catch(clear)
        })
      } else if (currentToken) {
        await loadMe().catch(clear)
      } else {
        setStatus('signed-out')
      }
    })()
    const onSignedOut = () => clear()
    window.addEventListener(SIGNED_OUT, onSignedOut)
    return () => {
      unsubscribe?.()
      window.removeEventListener(SIGNED_OUT, onSignedOut)
    }
  }, [clear, loadMe])

  const loginWithPin = useCallback(async (loginId: string, pin: string) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ login_id: loginId, pin }),
    })
    const data = await r.json().catch(() => ({ detail: 'The KaamAI server did not answer.' }))
    if (!r.ok) throw new Error(data.detail ?? 'Sign-in failed.')
    currentToken = data.token
    localStorage.setItem(TOKEN_KEY, data.token)
    setUser(data.user)
    setStatus('signed-in')
  }, [])

  const loginWithEmail = useCallback(
    async (email: string, password: string) => {
      const fb = await import('./firebase')
      await fb.signIn(email, password) // onSignedIn above then loads the employee
      currentToken = await fb.idToken()
      await loadMe()
    },
    [loadMe],
  )

  const logout = useCallback(async () => {
    if (mode === 'firebase') await (await import('./firebase')).signOutUser()
    clear()
  }, [mode, clear])

  const value = useMemo(
    () => ({ status, mode, user, loginWithPin, loginWithEmail, logout }),
    [status, mode, user, loginWithPin, loginWithEmail, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
