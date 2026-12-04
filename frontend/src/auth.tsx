// Sign-in for the whole app, and which store you are working in.
//
// A token says who you are; the store goes with every request (X-Store header, or
// ?store= for the live feed, bill images and the voice socket). The server checks your
// place in that store on every request, so an owner taking your access away works at once.
//
// AUTH_MODE on the server picks the methods:
//   simple   -> store code + login ID + PIN (shared floor phones), token in localStorage
//   firebase -> Firebase Auth (email/password or Google); the Firebase ID token is the bearer
//   both     -> either
// A Firebase account with no store yet starts one (/start) or joins one (code, QR, invite).
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

export interface User {
  id: number
  name: string
  /** owner | manager (has the desk) | employee */
  role: 'owner' | 'manager' | 'employee'
  desk: boolean
  store_id: number
  store_name: string
  position: string
  is_owner: boolean
  permissions: string[]
  limits: Record<string, string>
  language: string
}
export interface StorePlace {
  store_id: number
  name: string
  city: string | null
  status: 'active' | 'pending' | 'revoked' | 'rejected'
  position: string
  is_owner: boolean
}
export type Mode = 'simple' | 'firebase' | 'both'
/** no-store: signed in, but not (or no longer) part of any store; choose-store: in several. */
export type Status = 'loading' | 'signed-out' | 'signed-in' | 'no-store' | 'pending' | 'choose-store'

const TOKEN_KEY = 'kaam-token'
const STORE_KEY = 'kaam-store'
export const STORE_CODE_KEY = 'kaam-store-code'
let currentToken: string | null = localStorage.getItem(TOKEN_KEY)
let currentStore: string | null = localStorage.getItem(STORE_KEY)
// Set while a Firebase user is signed in: then its ID token is the bearer.
let firebaseToken: (() => Promise<string | null>) | null = null
const SIGNED_OUT = 'kaam-signed-out'
const LOST_ACCESS = 'kaam-lost-access'

async function bearer(): Promise<string | null> {
  if (firebaseToken) currentToken = await firebaseToken() // refreshed by Firebase when needed
  return currentToken
}

function setStore(id: number | null) {
  currentStore = id === null ? null : String(id)
  if (currentStore) localStorage.setItem(STORE_KEY, currentStore)
  else localStorage.removeItem(STORE_KEY)
}

/** fetch() for /api with the sign-in and store attached. 401 signs you out; losing access re-checks. */
export async function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const token = await bearer()
  const headers = new Headers(init.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (currentStore && !headers.has('X-Store')) headers.set('X-Store', currentStore)
  const r = await fetch(input, { ...init, headers })
  if (!input.startsWith('/api/auth/')) {
    if (r.status === 401) window.dispatchEvent(new Event(SIGNED_OUT))
    else if (r.status === 403 && /no longer have access|not part of this store/.test(await r.clone().text())) {
      window.dispatchEvent(new Event(LOST_ACCESS))
    }
  }
  return r
}

/** For things that can't carry headers: live feed, bill images, the voice socket. */
export function withToken(url: string): string {
  const params = new URLSearchParams()
  if (currentToken) params.set('token', currentToken)
  if (currentStore) params.set('store', currentStore)
  const q = params.toString()
  return q ? `${url}${url.includes('?') ? '&' : '?'}${q}` : url
}

async function post<T>(url: string, body: unknown): Promise<T> {
  const r = await apiFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That did not go through. Try again.')
  return data as T
}

interface AuthState {
  status: Status
  mode: Mode
  user: User | null
  /** The signed-in account and every store it belongs to (any status). */
  account: { email: string; name: string; stores: StorePlace[]; pinSession: boolean } | null
  can: (permission: string) => boolean
  loginWithPin: (storeCode: string, loginId: string, pin: string) => Promise<void>
  loginWithEmail: (email: string, password: string) => Promise<void>
  signUpWithEmail: (name: string, email: string, password: string) => Promise<void>
  loginWithGoogle: () => Promise<void>
  resetPassword: (email: string) => Promise<void>
  startStore: (body: { store_name: string; city: string; your_name: string; language: string }) => Promise<{ store_id: number; code: string }>
  joinStore: (code: string, name: string, language: string) => Promise<void>
  acceptInvite: (token: string, language: string) => Promise<void>
  switchStore: (storeId: number) => Promise<void>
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
    const me: User = await r.json()
    setStore(me.store_id)
    setUser(me)
    setStatus('signed-in')
  }, [])

  /** Who is signed in and which stores they are in; then pick the store to work in. */
  const loadAccount = useCallback(async () => {
    const r = await apiFetch('/api/auth/account')
    const data = await r.json().catch(() => ({}))
    if (r.status === 401) throw new Error(data.detail ?? 'Please sign in.')
    if (!r.ok) throw new Error(data.detail ?? 'Sign-in failed.')
    const stores: StorePlace[] = data.stores ?? []
    setAccount({ email: data.email ?? '', name: data.name || fbRef.current?.displayName() || '', stores, pinSession: !!data.pin_session })
    const active = stores.filter((s) => s.status === 'active')
    const saved = active.find((s) => String(s.store_id) === currentStore)
    if (saved || active.length === 1) {
      setStore((saved ?? active[0]).store_id)
      return loadMe()
    }
    setUser(null)
    if (active.length > 1) {
      setStore(null)
      setStatus('choose-store')
    } else {
      setStore(null)
      setStatus(stores.some((s) => s.status === 'pending') ? 'pending' : 'no-store')
    }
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
            await loadAccount().catch(clear) // a PIN session on a shared floor phone
          } else {
            clear()
          }
        })
      } else if (localStorage.getItem(TOKEN_KEY)) {
        await loadAccount().catch(clear)
      } else {
        setStatus('signed-out')
      }
    })()
    const onSignedOut = () => clear()
    const onLostAccess = () => void loadAccount().catch(clear)
    window.addEventListener(SIGNED_OUT, onSignedOut)
    window.addEventListener(LOST_ACCESS, onLostAccess)
    return () => {
      unsubscribe?.()
      window.removeEventListener(SIGNED_OUT, onSignedOut)
      window.removeEventListener(LOST_ACCESS, onLostAccess)
    }
  }, [clear, loadAccount])

  const loginWithPin = useCallback(
    async (storeCode: string, loginId: string, pin: string) => {
      const r = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ store_code: storeCode, login_id: loginId, pin }),
      })
      const data = await r.json().catch(() => ({ detail: 'The KaamAI server did not answer.' }))
      if (!r.ok) throw new Error(data.detail ?? 'Sign-in failed.')
      currentToken = data.token
      localStorage.setItem(TOKEN_KEY, data.token)
      if (storeCode.trim()) localStorage.setItem(STORE_CODE_KEY, storeCode.trim().toUpperCase())
      setStore(data.store_id)
      await loadAccount()
    },
    [loadAccount],
  )

  // Firebase sign-ins: onSignedIn above picks up the new user and loads the account.
  const viaFirebase = useCallback(
    async (run: (fb: Firebase) => Promise<void>) => {
      const fb = fbRef.current
      if (!fb) throw new Error('Email and Google sign-in are not switched on for this server.')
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
    if (!fbRef.current) throw new Error('Email sign-in is not switched on for this server.')
    await fbRef.current.resetPassword(email)
  }, [])

  const startStore = useCallback(
    async (body: { store_name: string; city: string; your_name: string; language: string }) => {
      const made = await post<{ store_id: number; code: string }>('/api/stores', body)
      setStore(made.store_id)
      await loadAccount()
      return made
    },
    [loadAccount],
  )
  const joinStore = useCallback(
    async (code: string, name: string, language: string) => {
      const r = await post<{ store_id: number; status: string }>(`/api/join/${encodeURIComponent(code.trim())}`, { name, language })
      if (r.status === 'active') setStore(r.store_id)
      await loadAccount()
    },
    [loadAccount],
  )
  const acceptInvite = useCallback(
    async (token: string, language: string) => {
      const r = await post<{ store_id: number }>(`/api/invites/open/${encodeURIComponent(token)}`, { language })
      setStore(r.store_id)
      await loadAccount()
    },
    [loadAccount],
  )
  const switchStore = useCallback(
    async (storeId: number) => {
      setStore(storeId)
      setStatus('loading')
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

  const can = useCallback((p: string) => !!user && (user.is_owner || user.permissions.includes(p)), [user])

  const value = useMemo(
    () => ({
      status, mode, user, account, can, loginWithPin, loginWithEmail, signUpWithEmail, loginWithGoogle, resetPassword,
      startStore, joinStore, acceptInvite, switchStore, refresh: loadAccount, logout,
    }),
    [status, mode, user, account, can, loginWithPin, loginWithEmail, signUpWithEmail, loginWithGoogle, resetPassword,
      startStore, joinStore, acceptInvite, switchStore, loadAccount, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
