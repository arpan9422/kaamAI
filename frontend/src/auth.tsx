// Sign-in for the whole app. The server decides who you are from the token;
// pages never send an employee id of their own.
//
// AUTH_MODE on the server picks the methods:
//   simple   -> login ID + PIN, token from /api/auth/login (kept in localStorage)
//   firebase -> Firebase Auth (email/password or Google); the Firebase ID token is the bearer
//   both     -> either: Firebase accounts, plus PINs for shared floor phones
// A new Firebase account first tells the server who it is (name, language), then waits
// until a manager approves it on the desk.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

export interface User {
  id: number
  name: string
  role: 'employee' | 'manager'
}
export type Mode = 'simple' | 'firebase' | 'both'
export type Status = 'loading' | 'signed-out' | 'signed-in' | 'needs-profile' | 'pending' | 'rejected'

const TOKEN_KEY = 'kaam-token'
let currentToken: string | null = localStorage.getItem(TOKEN_KEY)
// Set while a Firebase user is signed in: then its ID token is the bearer.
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
  if (r.status === 401 && !input.startsWith('/api/auth/')) window.dispatchEvent(new Event(SIGNED_OUT))
  return r
}

/** For things that can't carry headers: live feed, bill images, the voice socket. */
export function withToken(url: string): string {
  if (!currentToken) return url
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(currentToken)}`
}

interface AuthState {
  status: Status
  mode: Mode
  user: User | null
  /** The Firebase account while it has no approved KaamAI account yet. */
  account: { email: string; name: string } | null
  loginWithPin: (loginId: string, pin: string) => Promise<void>
  loginWithEmail: (email: string, password: string) => Promise<void>
  signUpWithEmail: (name: string, email: string, password: string) => Promise<void>
  loginWithGoogle: () => Promise<void>
  resetPassword: (email: string) => Promise<void>
  requestAccess: (name: string, language: string) => Promise<void>
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}

type Firebase = typeof import('./firebase')

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>('loading')
  const [mode, setMode] = useState<Mode>('simple')
  const [user, setUser] = useState<User | null>(null)
  const [account, setAccount] = useState<AuthState['account']>(null)
  const fbRef = useRef<Firebase | null>(null)

  const loadMe = useCallback(async () => {
    const r = await apiFetch('/api/auth/me')
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? 'Please sign in.')
    setUser(await r.json())
    setAccount(null)
    setStatus('signed-in')
  }, [])

  /** After a Firebase sign-in: is there an approved KaamAI account behind it? */
  const loadAccount = useCallback(async () => {
    const r = await apiFetch('/api/auth/account')
    const data = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(data.detail ?? 'Sign-in failed.')
    if (data.state === 'active') return loadMe()
    setUser(null)
    setAccount({ email: data.email ?? '', name: data.name || fbRef.current?.displayName() || '' })
    setStatus(data.state === 'none' ? 'needs-profile' : data.state === 'pending' ? 'pending' : 'rejected')
  }, [loadMe])

  const clear = useCallback(() => {
    currentToken = null
    firebaseToken = null
    localStorage.removeItem(TOKEN_KEY)
    setUser(null)
    setAccount(null)
    setStatus('signed-out')
  }, [])

  useEffect(() => {
    let unsubscribe: (() => void) | undefined
    ;(async () => {
      const cfg = await fetch('/api/auth/config').then((r) => r.json()).catch(() => ({ mode: 'simple' }))
      setMode(cfg.mode)
      if (cfg.mode === 'firebase' || cfg.mode === 'both') {
        const fb = await import('./firebase')
        fb.initFirebase(cfg.firebase ?? {})
        fbRef.current = fb
        unsubscribe = fb.onSignedIn(async (signedIn) => {
          if (signedIn) {
            firebaseToken = fb.idToken
            currentToken = await fb.idToken()
            localStorage.removeItem(TOKEN_KEY) // a Firebase sign-in replaces a PIN session
            await loadAccount().catch(clear)
          } else if (firebaseToken) {
            clear() // signed out of Firebase (here or in another tab)
          } else if (localStorage.getItem(TOKEN_KEY) && cfg.mode === 'both') {
            await loadMe().catch(clear) // a PIN session on a shared floor phone
          } else {
            clear()
          }
        })
      } else if (localStorage.getItem(TOKEN_KEY)) {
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
  }, [clear, loadMe, loadAccount])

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

  // Firebase sign-ins: onSignedIn above picks up the new user and loads the account.
  const viaFirebase = useCallback(
    async (run: (fb: Firebase) => Promise<void>) => {
      const fb = fbRef.current
      if (!fb) throw new Error('Firebase sign-in is not switched on for this server.')
      await run(fb)
      firebaseToken = fb.idToken
      currentToken = await fb.idToken()
      await loadAccount()
    },
    [loadAccount],
  )
  const loginWithEmail = useCallback((email: string, password: string) => viaFirebase((fb) => fb.signIn(email, password)), [viaFirebase])
  const signUpWithEmail = useCallback(
    (name: string, email: string, password: string) => viaFirebase((fb) => fb.signUp(name, email, password)),
    [viaFirebase],
  )
  const loginWithGoogle = useCallback(() => viaFirebase((fb) => fb.signInWithGoogle()), [viaFirebase])
  const resetPassword = useCallback(async (email: string) => {
    if (!fbRef.current) throw new Error('Firebase sign-in is not switched on for this server.')
    await fbRef.current.resetPassword(email)
  }, [])

  const requestAccess = useCallback(
    async (name: string, language: string) => {
      const r = await apiFetch('/api/auth/signup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, language }),
      })
      const data = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(data.detail ?? 'Could not send your request.')
      await loadAccount()
    },
    [loadAccount],
  )

  const logout = useCallback(async () => {
    if (firebaseToken) {
      firebaseToken = null
      await fbRef.current?.signOutUser()
    }
    clear()
  }, [clear])

  const value = useMemo(
    () => ({
      status, mode, user, account, loginWithPin, loginWithEmail, signUpWithEmail, loginWithGoogle,
      resetPassword, requestAccess, refresh: loadAccount, logout,
    }),
    [status, mode, user, account, loginWithPin, loginWithEmail, signUpWithEmail, loginWithGoogle, resetPassword,
      requestAccess, loadAccount, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
