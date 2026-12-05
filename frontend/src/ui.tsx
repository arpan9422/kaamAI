// Pieces shared by the floor screen and the manager desk.
import { useEffect, useState, type ReactNode } from 'react'
import { useAuth, withToken, type User } from './auth'
import { LanguageSwitch } from './i18n'
import { ThemeSwitch } from './theme'
import { Link, navigate } from './router'
import type { PendingAction } from './useVoice'

export function initials(name: string): string {
  return name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
}

export function rupees(v: unknown): string {
  const n = Number(v ?? 0)
  return `Rs ${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

/* ---------------------------------------------------------------- top bar */

export const EMPLOYEE_PAGES: [string, string][] = [
  ['talk', 'Talk'],
  ['shipments', 'My shipments'],
  ['stock', 'Stock'],
]
export const MANAGER_PAGES: [string, string][] = [
  ['overview', 'Overview'],
  ['money', 'Money'],
  ['stock', 'Stock'],
  ['reorder', 'Reorder'],
  ['import', 'From paper'],
  ['insights', 'Insights'],
  ['policies', 'Policies'],
  ['team', 'Team'],
  ['store', 'Store'],
  ['credits', 'AI credits'],
]

const has = (u: User, p: string) => u.is_owner || u.permissions.includes(p)

/** The desk pages this person's position opens. */
export function deskPages(u: User): string[] {
  const allowed: Record<string, boolean> = {
    money: has(u, 'see_money') || has(u, 'see_costs'),
    team: has(u, 'manage_team'),
    store: has(u, 'manage_store') || has(u, 'manage_team'),
    reorder: has(u, 'see_costs'),
    import: has(u, 'manage_store') || has(u, 'see_costs') || has(u, 'see_money'),
  }
  return MANAGER_PAGES.map(([k]) => k).filter((k) => allowed[k] ?? true)
}

/** Who is signed in, with store switching, the other screen, theme and sign out. */
function ProfileMenu({ area, up = false, wide = false }: { area: 'employee' | 'manager'; up?: boolean; wide?: boolean }) {
  const { user, account, logout, switchStore } = useAuth()
  const [menu, setMenu] = useState(false)
  if (!user) return null
  const otherStores = (account?.stores ?? []).filter((s) => s.status === 'active' && s.store_id !== user.store_id)
  const item = 'block w-full px-4 py-2.5 text-left text-[15px] hover:bg-floor'
  return (
    <div className={`relative ${wide ? 'w-full' : ''}`}>
      <button
        onClick={() => setMenu((m) => !m)}
        aria-expanded={menu}
        aria-haspopup="menu"
        className={`flex items-center gap-2 rounded-full bg-paper py-1 pr-3 pl-1 shadow-[0_1px_0_rgb(28_36_51/0.15)] ${wide ? 'w-full' : ''}`}
      >
        <span translate="no" className={`grid size-8 shrink-0 place-items-center rounded-full text-sm font-semibold text-paper ${user.desk ? 'bg-stamp' : 'bg-ink'}`}>
          {initials(user.name)}
        </span>
        <span className={`min-w-0 truncate text-left text-[15px] font-medium ${wide ? 'flex-1' : 'hidden sm:inline'}`}>
          {wide ? user.name : user.name.split(' ')[0]}
        </span>
        <svg viewBox="0 0 24 24" className={`size-4 shrink-0 text-ink-soft ${up ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden>
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {menu && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setMenu(false)} aria-hidden />
          <div
            role="menu"
            className={`absolute z-40 w-64 overflow-hidden rounded-lg bg-paper shadow-xl ring-1 ring-ink/10 ${up ? 'bottom-full left-0 mb-2' : 'right-0 mt-2'}`}
          >
            <div className="border-b border-ink/10 px-4 py-3">
              <p className="font-semibold">{user.name}</p>
              <p className="text-sm text-ink-soft">
                {user.position}, {user.store_name}
              </p>
              {!wide && (
                <div className="mt-2 flex flex-wrap gap-2 sm:hidden">
                  <LanguageSwitch />
                  <ThemeSwitch />
                </div>
              )}
            </div>
            {otherStores.length > 0 && (
              <div className="border-b border-ink/10 py-1">
                <p className="px-4 pt-1.5 text-[13px] font-semibold text-ink-soft">Switch store</p>
                {otherStores.map((s) => (
                  <button
                    key={s.store_id}
                    role="menuitem"
                    onClick={() => {
                      setMenu(false)
                      void switchStore(s.store_id).then(() => navigate('/', true))
                    }}
                    className="block w-full px-4 py-2 text-left text-[15px] hover:bg-floor"
                  >
                    {s.name}
                    <span className="block text-[13px] text-ink-soft">{s.position}</span>
                  </button>
                ))}
              </div>
            )}
            {user.desk && (
              <button
                role="menuitem"
                onClick={() => {
                  setMenu(false)
                  navigate(area === 'manager' ? '/employee/talk' : '/manager/overview')
                }}
                className={item}
              >
                {area === 'manager' ? 'Go to the floor screen' : 'Go to the manager desk'}
              </button>
            )}
            {!account?.pinSession && (
              <button
                role="menuitem"
                onClick={() => {
                  setMenu(false)
                  navigate('/stores')
                }}
                className={item}
              >
                Add or join a store
              </button>
            )}
            <button
              role="menuitem"
              onClick={() => {
                setMenu(false)
                void logout().then(() => navigate('/login', true))
              }}
              className={`${item} font-semibold text-hold`}
            >
              Sign out
            </button>
          </div>
        </>
      )}
    </div>
  )
}

function Brand({ area }: { area: 'employee' | 'manager' }) {
  return (
    <>
      <span translate="no" className="font-stencil text-[28px] leading-none tracking-wide">
        KaamAI
      </span>
      <span className={`rounded px-1.5 py-0.5 text-[12px] font-bold ${area === 'manager' ? 'bg-stamp text-paper' : 'bg-hazard text-on-hazard'}`}>
        {area === 'manager' ? 'Desk' : 'Floor'}
      </span>
    </>
  )
}

/** Top bar for the floor screen: its pages, and who is signed in. */
export function TopBar({ area, page, right }: { area: 'employee' | 'manager'; page: string; right?: ReactNode }) {
  const { user } = useAuth()
  const allowed = user ? deskPages(user) : []
  const pages = area === 'employee' ? EMPLOYEE_PAGES : MANAGER_PAGES.filter(([k]) => allowed.includes(k))
  const nav = (
    <nav aria-label={area === 'employee' ? 'Floor pages' : 'Manager pages'} className="flex gap-1 overflow-x-auto">
      {pages.map(([key, label]) => (
        <Link
          key={key}
          to={`/${area}/${key}`}
          current={page === key}
          className={`shrink-0 border-b-[3px] px-3 py-2 text-[16px] font-semibold whitespace-nowrap ${
            page === key ? 'border-ink text-ink' : 'border-transparent text-ink-soft hover:text-ink'
          }`}
        >
          {label}
        </Link>
      ))}
    </nav>
  )

  return (
    <header className="sticky top-0 z-20 bg-floor/95 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 pt-2.5 sm:px-6">
        <div className="flex min-w-0 items-center gap-6">
          <Link to={`/${area}/${pages[0][0]}`} className="flex min-w-0 shrink-0 items-baseline gap-2">
            <Brand area={area} />
            {user && <span className="hidden max-w-[14rem] truncate text-[15px] font-semibold text-ink-soft xl:inline">{user.store_name}</span>}
          </Link>
          <div className="hidden md:block">{nav}</div>
        </div>
        <div className="flex shrink-0 items-center gap-3 pb-1.5 md:pb-0">
          {right}
          <ThemeSwitch className="hidden sm:flex" />
          <LanguageSwitch className="hidden sm:flex" />
          <ProfileMenu area={area} />
        </div>
      </div>
      <div className="mx-auto max-w-6xl px-2 sm:px-4 md:hidden">{nav}</div>
      <div className="hazard-tape mt-1 h-1.5" aria-hidden />
    </header>
  )
}

/* ---------------------------------------------------------------- desk sidebar */

// One line drawing per desk page, on a 24px grid.
const PAGE_ICONS: Record<string, ReactNode> = {
  overview: <path d="M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z" />,
  money: <path d="M7 5h10M7 9h10M9 5c4 0 5 4 0 4H7l7 10" />,
  stock: <path d="M3 8l9-4 9 4-9 4-9-4zM3 8v8l9 4 9-4V8M12 12v8" />,
  reorder: <path d="M4 12a8 8 0 0 1 14-5.3M20 4v4h-4M20 12a8 8 0 0 1-14 5.3M4 20v-4h4" />,
  import: <path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5" />,
  insights: <path d="M4 20V10M10 20V4M16 20v-8M22 20H2" />,
  policies: <path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11M9 8h6" />,
  team: <path d="M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18.5 14a6.5 6.5 0 0 1 3 6" />,
  store: <path d="M3 9l1.5-5h15L21 9M3 9h18v2a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0zM5 13v7h14v-7M10 20v-5h4v5" />,
  credits: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v10M9.5 9.5c0-1.1 1.1-2 2.5-2s2.5.9 2.5 2-1.1 1.8-2.5 2.2-2.5 1.1-2.5 2.3 1.1 2 2.5 2 2.5-.9 2.5-2" />,
}

function DeskNav({ page, onPick }: { page: string; onPick?: () => void }) {
  const { user } = useAuth()
  const allowed = user ? deskPages(user) : []
  return (
    <nav aria-label="Manager pages" className="flex flex-col gap-0.5">
      {MANAGER_PAGES.filter(([k]) => allowed.includes(k)).map(([key, label]) => {
        const here = page === key
        return (
          <Link
            key={key}
            to={`/manager/${key}`}
            current={here}
            onClick={onPick}
            className={`flex items-center gap-3 rounded-lg py-2 pr-3 text-[16px] font-semibold ${
              here ? 'bg-paper text-ink shadow-[0_1px_0_rgb(28_36_51/0.15)]' : 'text-ink-soft hover:bg-floor-deep hover:text-ink'
            }`}
          >
            <span className={`h-5 w-1 shrink-0 rounded-full ${here ? 'bg-stamp' : 'bg-transparent'}`} aria-hidden />
            <svg viewBox="0 0 24 24" className="size-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              {PAGE_ICONS[key]}
            </svg>
            {label}
          </Link>
        )
      })}
    </nav>
  )
}

/** The manager desk: a sidebar of pages on wide screens, a drawer on phones and tablets. */
export function DeskShell({ page, status, children }: { page: string; status?: ReactNode; children: ReactNode }) {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  const label = MANAGER_PAGES.find(([k]) => k === page)?.[1] ?? 'Desk'

  useEffect(() => {
    if (!open) return
    const close = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [open])

  const side = (
    <div className="flex h-full flex-col gap-5 px-3 py-4">
      <div>
        <Link to="/manager/overview" className="flex items-baseline gap-2 px-2" onClick={() => setOpen(false)}>
          <Brand area="manager" />
        </Link>
        {user && (
          <p className="mt-1 truncate px-2 text-[15px] font-semibold text-ink-soft" title={user.store_name}>
            {user.store_name}
          </p>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <DeskNav page={page} onPick={() => setOpen(false)} />
      </div>
      <div className="flex flex-col gap-3 border-t border-ink/10 pt-4">
        {status && <div className="px-2">{status}</div>}
        <div className="flex flex-wrap items-center gap-2 px-1">
          <LanguageSwitch />
          <ThemeSwitch />
        </div>
        <ProfileMenu area="manager" up wide />
      </div>
    </div>
  )

  return (
    <div className="min-h-dvh lg:pl-64">
      {/* Wide screens: the sidebar stays put, with the safety tape down its edge. */}
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-64 bg-floor lg:block">
        <div className="hazard-tape absolute inset-y-0 right-0 w-1.5" aria-hidden />
        <div className="h-full pr-1.5">{side}</div>
      </aside>

      {/* Phones and tablets: a slim bar with the page name and a menu button. */}
      <header className="sticky top-0 z-20 bg-floor/95 backdrop-blur lg:hidden">
        <div className="flex items-center gap-3 px-4 py-2.5">
          <button
            onClick={() => setOpen(true)}
            aria-label="Open the desk pages"
            aria-expanded={open}
            className="grid size-10 shrink-0 place-items-center rounded-lg bg-paper shadow-[0_1px_0_rgb(28_36_51/0.15)]"
          >
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden>
              <path d="M4 7h16M4 12h16M4 17h16" />
            </svg>
          </button>
          <span className="min-w-0 flex-1 truncate text-[19px] font-semibold">{label}</span>
          <span className="hidden sm:block">{status}</span>
          <ProfileMenu area="manager" />
        </div>
        <div className="hazard-tape h-1.5" aria-hidden />
      </header>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Desk pages">
          <div className="absolute inset-0 bg-on-hazard/50" onClick={() => setOpen(false)} aria-hidden />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] bg-floor shadow-2xl">
            <button
              onClick={() => setOpen(false)}
              aria-label="Close"
              className="absolute top-3 right-3 grid size-9 place-items-center rounded-lg text-ink-soft hover:bg-floor-deep hover:text-ink"
            >
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden>
                <path d="M6 6l12 12M18 6 6 18" />
              </svg>
            </button>
            {side}
          </aside>
        </div>
      )}

      {children}
    </div>
  )
}

export function LiveDot({ state, label }: { state: 'idle' | 'connecting' | 'live' | 'error'; label: string }) {
  const dot = {
    idle: 'bg-ink-soft/40',
    connecting: 'bg-hazard-deep animate-pulse',
    live: 'bg-go',
    error: 'bg-hold',
  }[state]
  return (
    <span className="flex items-center gap-2 text-[15px] text-ink-soft" role="status">
      <span className={`size-2.5 rounded-full ${dot}`} />
      {label}
    </span>
  )
}

/* ---------------------------------------------------------------- challan + stamp */

export const KIND_LABEL: Record<string, string> = {
  create_order: 'New order',
  create_shipment: 'New shipment',
  receive_stock: 'Stock received',
  pay_supplier: 'Supplier payment',
  undo_transaction: 'Undo',
  update_dispatch_status: 'Shipment status',
  record_delivery: 'Delivery record',
  record_payment: 'Payment received',
  record_expense: 'Expense',
  amend_pending_action: 'Change',
  confirm_action: 'Confirmation',
}

export function Stamp({ text, tone, animate = true }: { text: string; tone: 'stamp' | 'hold' | 'muted'; animate?: boolean }) {
  const color = { stamp: 'text-stamp', hold: 'text-hold', muted: 'text-ink-soft' }[tone]
  return (
    <span
      className={`stamp ${animate ? 'stamp-in' : ''} pointer-events-none inline-block px-3 py-0.5 text-[34px] leading-none tracking-wider ${color}`}
      style={animate ? undefined : { transform: 'rotate(-9deg)', opacity: 0.9 }}
      aria-label={`Status: ${text.toLowerCase()}`}
    >
      {text}
    </span>
  )
}

function stampFor(items: PendingAction[]): { text: string; tone: 'stamp' | 'hold' | 'muted' } | null {
  if (items.some((a) => a.status === 'draft' || a.status === 'awaiting_approval')) return null
  const a = items[items.length - 1]
  if (a.status === 'blocked') return { text: 'HOLD', tone: 'hold' }
  if (a.status === 'cancelled') {
    return a.result?.status === 'rejected' ? { text: 'REJECTED', tone: 'hold' } : { text: 'CANCELLED', tone: 'muted' }
  }
  if (a.status === 'committed') {
    if (items.length > 1) return { text: 'DONE', tone: 'stamp' }
    const s = a.result?.shipment_status as string | undefined
    if (s) return { text: s === 'created' ? 'PACKED' : s.toUpperCase(), tone: 'stamp' }
    return { text: a.kind === 'record_payment' ? 'RECEIVED' : a.kind === 'receive_stock' ? 'IN STOCK' : a.kind === 'create_order' ? 'ORDERED' : a.kind === 'pay_supplier' ? 'PAID' : a.kind === 'undo_transaction' ? 'REVERSED' : 'RECORDED', tone: 'stamp' }
  }
  return null
}

export function Challan(props: { items: PendingAction[]; busy?: boolean; onConfirm?: () => void; onCancel?: () => void }) {
  const { items, busy, onConfirm, onCancel } = props
  if (items.length === 0) {
    return (
      <div className="rounded-sm border-2 border-dashed border-ink/20 px-5 py-6 text-[17px] leading-snug text-ink-soft">
        When you ask for a change, by voice or by tapping, it appears here as a challan. Nothing is saved until you say <b className="text-ink">haan</b> or tap Confirm.
      </div>
    )
  }
  const stamp = stampFor(items)
  const drafting = items.some((a) => a.status === 'draft')
  const waiting = items.some((a) => a.status === 'awaiting_approval')
  const needsApproval = items.some((a) => a.status === 'draft' && a.needs_approval)
  const single = items.length === 1 ? items[0] : null
  const shipmentId = single?.result?.shipment_id as number | undefined
  const approver = items.find((a) => a.approver)?.approver
  const key = items.map((a) => `${a.id}${a.status}`).join('-')

  return (
    <article
      key={key}
      className="relative overflow-hidden rounded-b-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]"
      aria-live="polite"
    >
      <div className="perforated h-2.5" aria-hidden />
      <div className="px-5 pt-3 pb-5 sm:px-6">
        <header className="flex items-baseline justify-between gap-3 border-b border-ink/15 pb-2">
          <h2 className="text-[17px] font-semibold">
            {single ? (KIND_LABEL[single.kind] ?? 'Action') : `${items.length} things, one yes`}
          </h2>
          <span className="text-[15px] text-ink-soft tabular-nums">
            {shipmentId ? `Shipment #${shipmentId}` : single && single.id > 0 ? `Draft ${single.id}` : ''}
          </span>
        </header>
        {single ? (
          <p className={`mt-3 text-[22px] leading-snug font-medium ${single.status === 'cancelled' ? 'line-through decoration-2 opacity-60' : ''}`}>
            {single.summary}
          </p>
        ) : (
          <ul className="mt-3 flex flex-col gap-2">
            {items.map((a) => (
              <li key={a.id} className={`flex gap-3 text-[19px] leading-snug font-medium ${a.status === 'cancelled' ? 'line-through opacity-60' : ''}`}>
                <span className="mt-[9px] size-2 shrink-0 rounded-full bg-ink/40" aria-hidden />
                <span>
                  {a.summary}
                  {a.status === 'awaiting_approval' && <span className="ml-2 text-[15px] font-semibold text-hazard-deep">with manager</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
        <div className={`mt-4 text-[17px] ${stamp ? 'pr-40' : ''}`}>
          {drafting && (
            <p className="waiting font-semibold">
              Bolo <span className="text-go">haan</span> or tap Confirm
            </p>
          )}
          {drafting && onConfirm && (
            <div className="mt-3 flex gap-3">
              <button
                disabled={busy}
                onClick={onConfirm}
                className="flex-1 rounded-lg bg-go py-2.5 text-[17px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50 sm:flex-none sm:px-8"
              >
                Confirm
              </button>
              <button
                disabled={busy}
                onClick={onCancel}
                className="rounded-lg border-2 border-hold px-5 text-[17px] font-semibold text-hold focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50"
              >
                Cancel
              </button>
            </div>
          )}
          {needsApproval && <p className="mt-1 text-[15px] text-ink-soft">After your haan this goes to the manager for approval.</p>}
          {waiting && !drafting && (
            <p className="flex items-center gap-2 font-semibold">
              <span className="size-2.5 animate-pulse rounded-full bg-hazard-deep" aria-hidden />
              Waiting for manager approval
            </p>
          )}
          {waiting && single?.reason && <p className="mt-1 text-[15px] text-ink-soft">{single.reason}</p>}
          {stamp?.tone === 'stamp' && <p className="text-ink-soft">{approver ? `Approved by ${approver}. Saved.` : 'Saved and logged.'}</p>}
          {stamp?.text === 'HOLD' && <p className="text-ink-soft">Nothing was saved.</p>}
          {stamp?.text === 'REJECTED' && <p className="text-ink-soft">{approver ? `${approver} said no.` : 'Rejected.'} Nothing was saved.</p>}
        </div>
      </div>
      {stamp && (
        <span className="absolute right-4 bottom-4">
          <Stamp text={stamp.text} tone={stamp.tone} />
        </span>
      )}
    </article>
  )
}

/* ---------------------------------------------------------------- activity wording */

export type Tone = 'ok' | 'wait' | 'stop' | 'pending'

export function describe(tool: string, args: Record<string, unknown>, r?: Record<string, unknown>): { text: string; tone: Tone; image?: string } {
  const status = r?.status as string | undefined
  if (!r) return { text: `Working: ${tool.replaceAll('_', ' ')}…`, tone: 'pending' }
  if (tool === 'approve_action') {
    return r.ok
      ? { text: `Approved: ${String(r.message ?? `shipment #${r.shipment_id} ${r.shipment_status ?? 'saved'}`)}`, tone: 'ok' }
      : { text: `Approved, but stopped: ${String(r.error ?? '')}`, tone: 'stop' }
  }
  if (tool === 'reject_action') return { text: 'Rejected a request', tone: 'stop' }
  if (status === 'blocked' || status === 'error') {
    if (r.reason === 'not_read_back' || r.reason === 'no_spoken_yes') return { text: 'Waited for a clear haan before saving', tone: 'wait' }
    return { text: `Stopped: ${String(r.error ?? 'not allowed')}`, tone: 'stop' }
  }
  if (status === 'no_camera') return { text: 'Asked to turn the camera on', tone: 'wait' }
  if (status === 'needs_clarification' || status === 'not_found') {
    return { text: `Asked for a detail: ${String(r.question ?? r.error ?? '')}`, tone: 'wait' }
  }
  switch (tool) {
    case 'check_stock': {
      const p = r.product as { name: string; unit: string } | undefined
      return { text: p ? `Checked stock: ${r.available_total} ${p.unit} of ${p.name}` : 'Checked stock', tone: 'ok' }
    }
    case 'get_order':
      return { text: r.order_ref ? `Looked up order ${r.order_ref}${r.customer ? ` for ${r.customer}` : ''}` : 'Looked up an order', tone: 'ok' }
    case 'get_shipment':
      return { text: r.shipment_id ? `Looked up shipment #${r.shipment_id}: ${r.status}` : 'Looked up a shipment', tone: 'ok' }
    case 'get_last_price': {
      const last = (r.recent_purchases as { unit_cost: string; supplier: string }[] | undefined)?.[0]
      const p = r.product as { name: string; unit: string } | undefined
      return { text: last ? `Checked last price: ${p?.name} at ${rupees(last.unit_cost)}/${p?.unit} from ${last.supplier}` : `No earlier purchase of ${p?.name}`, tone: 'ok' }
    }
    case 'search_sops': {
      if (!r.found) return { text: `Checked the SOPs: not covered (“${String(args.question ?? '')}”)`, tone: 'wait' }
      const top = (r.passages as { source: string; section: string | null }[])[0]
      return { text: `Checked the SOPs: ${top.source}${top.section ? `, ${top.section}` : ''}`, tone: 'ok' }
    }
    case 'get_payable':
      return { text: `Checked supplier account: we owe ${r.supplier} ${rupees(r.we_owe)}`, tone: 'ok' }
    case 'get_profit':
      return { text: `Checked profit (${r.period}): net ${rupees(r.net_profit)} on sales of ${rupees(r.sales)}`, tone: 'ok' }
    case 'get_balance':
      return { text: `Checked balance: ${r.party} owes ${rupees(r.outstanding)}`, tone: 'ok' }
    case 'create_order':
    case 'create_shipment':
    case 'update_dispatch_status':
    case 'record_delivery':
    case 'record_payment':
    case 'record_expense':
    case 'receive_stock':
    case 'pay_supplier':
    case 'undo_transaction':
    case 'amend_pending_action':
      return {
        text: `${tool === 'amend_pending_action' ? 'Corrected' : 'Drafted'} for read-back: ${String(r.read_back ?? '')}${r.needs_manager_approval ? ' (needs manager)' : ''}`,
        tone: 'wait',
      }
    case 'look_and_count': {
      const image = r.photo_url ? String(r.photo_url) : undefined
      const what = String(args.what ?? '')
      if (r.sure === false) {
        const counts = (r.counts as { count: number }[] | undefined)?.map((c) => c.count).join(' and ') ?? String(r.count)
        return { text: `Camera count not sure: ${counts} ${what}. Asked to count again`, tone: 'wait', image }
      }
      if (r.expected == null) return { text: `Counted by camera: ${r.count} ${what}`, tone: 'ok', image }
      return {
        text: `Counted by camera: ${r.count} / ${r.expected} ${what} (${String(r.against)})${r.matches ? '' : ', does not match'}`,
        tone: r.matches ? 'ok' : 'wait',
        image,
      }
    }
    case 'import_register':
      return {
        text:
          r.kind === 'stock'
            ? `Brought in a stock register: ${r.products_updated} counts updated, ${r.products_created} new items`
            : `Brought in a khata: ${r.balances} opening balances`,
        tone: 'ok',
      }
    case 'report_damage':
      return {
        text: r.damaged
          ? `Damage photo${r.shipment_id ? ` for shipment #${r.shipment_id}` : ''}: ${String(r.description ?? '')}`
          : 'Camera check: no damage seen',
        tone: r.damaged ? 'stop' : 'ok',
        image: r.photo_url ? String(r.photo_url) : undefined,
      }
    case 'confirm_action':
      if (status === 'sent_for_approval') return { text: String(r.message ?? 'Sent to the manager'), tone: 'wait' }
      return { text: `Saved: ${String(r.message ?? `shipment #${r.shipment_id} ${r.shipment_status}`)}`, tone: 'ok' }
    case 'cancel_action':
      return { text: 'Cancelled the draft', tone: 'ok' }
    default:
      return { text: tool.replaceAll('_', ' '), tone: 'ok' }
  }
}

const TONE: Record<Tone, string> = {
  ok: 'bg-go',
  wait: 'bg-hazard-deep',
  stop: 'bg-hold',
  pending: 'bg-ink-soft/40 animate-pulse',
}

export interface TimelineItem {
  id: number | string
  text: string
  tone: Tone
  who?: string
  at?: string
  title?: string
  image?: string
}

export function Timeline({ items, empty, max = 'max-h-72' }: { items: TimelineItem[]; empty: string; max?: string }) {
  if (items.length === 0) return <p className="text-[17px] text-ink-soft">{empty}</p>
  return (
    <ol
      className={`flex ${max} flex-col overflow-y-auto bg-no-repeat`}
      style={{
        backgroundImage: 'linear-gradient(rgb(28 36 51 / 0.15), rgb(28 36 51 / 0.15))',
        backgroundSize: '2px 100%',
        backgroundPosition: '4px 0',
      }}
    >
      {items.map((t) => (
        <li key={t.id} className="relative py-2 pl-6 text-[16px] leading-snug" title={t.title}>
          <span className={`absolute top-[15px] left-0 size-2.5 rounded-full ring-4 ring-floor ${TONE[t.tone]}`} aria-hidden />
          {(t.who || t.at) && (
            <span className="mr-2 text-[14px] text-ink-soft tabular-nums">
              {t.at}
              {t.who && <b className="ml-1.5 font-semibold text-ink">{t.who}</b>}
            </span>
          )}
          {t.text}
          {t.image && (
            <a href={withToken(t.image)} target="_blank" rel="noreferrer" className="mt-1.5 block w-fit">
              <img src={withToken(t.image)} alt="Camera photo" loading="lazy" className="h-20 rounded-lg object-cover" />
            </a>
          )}
        </li>
      ))}
    </ol>
  )
}
