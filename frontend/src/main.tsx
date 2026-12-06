import { StrictMode, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App, { type Tab } from './App.tsx'
import { AuthProvider, useAuth, type User } from './auth'
import { LanguageProvider } from './i18n'
import { ThemeProvider } from './theme'
import Desk, { deskPages, type DeskPage } from './Desk.tsx'
import Login from './Login.tsx'
import { AccountGate, InvitePage, JoinPage, StartStore, StorePicker } from './onboarding.tsx'
import Home from './Home'
import AdminPage from './admin'
import { navigate, segments, usePath } from './router'

const EMPLOYEE_TABS: Tab[] = ['talk', 'shipments', 'stock']
let firstVisit = true // only the first page of a visit says which site sent you

/**
 * Routes
 *   /                      the homepage (signed out); your own home page (signed in)
 *   /login
 *   /start                 start a store (owner)
 *   /join/:code            join a store by code or QR poster
 *   /invite/:token         accept an invite link
 *   /stores                switch store, or add / join another
 *   /admin, /admin/store/:id   the platform admin page (admin key only)
 *   /employee/:page        talk | shipments | stock                    (everyone in a store)
 *   /manager/:page         overview | money | stock | reorder | import | insights | policies | team | store | credits
 *                          (the desk: positions that approve, run the team or see the money;
 *                          each page also needs its own permission)
 * Anything else goes to your own home page.
 */
function Root() {
  const { status, user } = useAuth()
  const path = usePath()
  const [area, page] = segments(path)
  const pages = user ? deskPages(user) : []
  const home = user?.desk ? `/manager/${pages[0] ?? 'overview'}` : '/employee/talk'
  const open = area === 'join' || area === 'invite' || area === 'start'
  const admin = area === 'admin' // its own sign-in (the admin key), outside store sign-in

  let redirect: string | null = null
  if (admin) redirect = null
  else if (status === 'signed-out' && area && area !== 'login' && !open) redirect = `/login?next=${encodeURIComponent(path)}`
  else if ((status === 'no-store' || status === 'pending' || status === 'choose-store') && area === 'login') redirect = '/'
  else if (status === 'signed-in') {
    if (area === 'login') {
      const next = new URLSearchParams(location.search).get('next') ?? ''
      // Only same-site paths: a crafted ?next= can't send someone elsewhere.
      redirect = next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : home
    } else if (area === 'employee' && !EMPLOYEE_TABS.includes(page as Tab)) redirect = '/employee/talk'
    else if (area === 'manager' && !user?.desk) redirect = '/employee/talk'
    else if (area === 'manager' && !pages.includes(page as DeskPage)) redirect = home
    else if (!open && area !== 'employee' && area !== 'manager' && area !== 'stores') redirect = home
  }
  useEffect(() => {
    if (redirect) navigate(redirect, true)
  }, [redirect])

  // Website visits for the admin page: the page you end up on (not redirects), never /admin.
  useEffect(() => {
    if (admin || redirect || status === 'loading') return
    const referrer = firstVisit ? document.referrer : ''
    firstVisit = false
    fetch('/api/visit', {
      method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, referrer, signed_in: status === 'signed-in' }),
    }).catch(() => {})
  }, [path, admin, redirect, status])

  useEffect(() => {
    const names: Record<string, string> = {
      admin: 'Admin', employee: 'Floor', manager: 'Manager desk', login: 'Sign in', join: 'Join a store', invite: 'Invite', start: 'Start your store', stores: 'Your stores',
    }
    document.title = `KaamAI · ${names[area] ?? 'KaamAI'}${user && area !== 'admin' ? ` · ${user.store_name}` : ''}`
  }, [area, user])

  if (admin) return <AdminPage />
  if (status === 'loading' || redirect) {
    return <div className="grid min-h-dvh place-items-center font-stencil text-[40px] text-ink/30">KaamAI</div>
  }
  if (status === 'signed-out' && !area) return <Home />
  if (area === 'join' && page) return <JoinPage code={page} />
  if (area === 'invite' && page) return <InvitePage token={page} />
  if (area === 'start') return <StartStore />
  if (status === 'no-store' || status === 'pending' || status === 'choose-store') return <AccountGate />
  if (area === 'stores') return <StorePicker adding />
  if (area === 'login') return <Login />
  if (area === 'manager') return <Desk key={`desk-${user?.store_id}`} page={page as DeskPage} />
  return <App key={`floor-${(user as User).store_id}`} tab={page as Tab} />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
    <AuthProvider>
      <LanguageProvider>
        <Root />
      </LanguageProvider>
    </AuthProvider>
    </ThemeProvider>
  </StrictMode>,
)
