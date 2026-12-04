import { StrictMode, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App, { type Tab } from './App.tsx'
import { AuthProvider, useAuth } from './auth'
import Desk, { type DeskPage } from './Desk.tsx'
import Login, { AccountGate } from './Login.tsx'
import { navigate, segments, usePath } from './router'

const EMPLOYEE_TABS: Tab[] = ['talk', 'shipments', 'stock']
const DESK_PAGES: DeskPage[] = ['overview', 'money', 'stock', 'insights', 'policies']

/**
 * Routes
 *   /login
 *   /employee/:page   talk | shipments | stock          (everyone signed in)
 *   /manager/:page    overview | money | stock | insights | policies   (managers)
 * Anything else goes to your own home page.
 */
function Root() {
  const { status, user } = useAuth()
  const path = usePath()
  const [area, page] = segments(path)
  const home = user?.role === 'manager' ? '/manager/overview' : '/employee/talk'

  let redirect: string | null = null
  if (status === 'signed-out' && area !== 'login') redirect = `/login?next=${encodeURIComponent(path)}`
  else if (status === 'signed-in') {
    if (area === 'login') {
      const next = new URLSearchParams(location.search).get('next') ?? ''
      // Only same-site paths: a crafted ?next= can't send someone elsewhere.
      redirect = next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : home
    }
    else if (area === 'employee' && !EMPLOYEE_TABS.includes(page as Tab)) redirect = '/employee/talk'
    else if (area === 'manager' && user?.role !== 'manager') redirect = '/employee/talk'
    else if (area === 'manager' && !DESK_PAGES.includes(page as DeskPage)) redirect = '/manager/overview'
    else if (area !== 'employee' && area !== 'manager') redirect = home
  }
  useEffect(() => {
    if (redirect) navigate(redirect, true)
  }, [redirect, home])

  useEffect(() => {
    const names: Record<string, string> = { employee: 'Floor', manager: 'Manager desk', login: 'Sign in' }
    document.title = `KaamAI · ${names[area] ?? 'KaamAI'}`
  }, [area])

  if (status === 'needs-profile' || status === 'pending' || status === 'rejected') return <AccountGate />
  if (status === 'loading' || redirect) {
    return <div className="grid min-h-dvh place-items-center font-stencil text-[40px] text-ink/30">KaamAI</div>
  }
  if (area === 'login') return <Login />
  if (area === 'manager') return <Desk key="desk" page={page as DeskPage} />
  return <App key="floor" tab={page as Tab} />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <Root />
    </AuthProvider>
  </StrictMode>,
)
