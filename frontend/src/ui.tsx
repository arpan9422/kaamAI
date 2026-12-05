// Pieces shared by the floor screen and the manager desk.
import { useState, type ReactNode } from 'react'
import { useAuth, withToken, type User } from './auth'
import { LanguageSwitch } from './i18n'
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

/** Top bar: where you are (floor or manager), its pages, and who is signed in. */
export function TopBar({ area, page, right }: { area: 'employee' | 'manager'; page: string; right?: ReactNode }) {
  const { user, account, logout, switchStore } = useAuth()
  const [menu, setMenu] = useState(false)
  const allowed = user ? deskPages(user) : []
  const pages = area === 'employee' ? EMPLOYEE_PAGES : MANAGER_PAGES.filter(([k]) => allowed.includes(k))
  const otherStores = (account?.stores ?? []).filter((s) => s.status === 'active' && s.store_id !== user?.store_id)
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
            <span translate="no" className="font-stencil text-[28px] leading-none tracking-wide">KaamAI</span>
            <span className={`rounded px-1.5 py-0.5 text-[12px] font-bold ${area === 'manager' ? 'bg-stamp text-paper' : 'bg-hazard text-ink'}`}>
              {area === 'manager' ? 'Desk' : 'Floor'}
            </span>
            {user && <span className="hidden max-w-[14rem] truncate text-[15px] font-semibold text-ink-soft xl:inline">{user.store_name}</span>}
          </Link>
          <div className="hidden md:block">{nav}</div>
        </div>
        <div className="flex shrink-0 items-center gap-3 pb-1.5 md:pb-0">
          {right}
          <LanguageSwitch className="hidden sm:flex" />
          {user && (
            <div className="relative">
              <button
                onClick={() => setMenu((m) => !m)}
                aria-expanded={menu}
                aria-haspopup="menu"
                className="flex items-center gap-2 rounded-full bg-paper py-1 pr-3 pl-1 shadow-[0_1px_0_rgb(28_36_51/0.15)]"
              >
                <span translate="no" className={`grid size-8 place-items-center rounded-full text-sm font-semibold text-paper ${user.desk ? 'bg-stamp' : 'bg-ink'}`}>
                  {initials(user.name)}
                </span>
                <span className="hidden text-[15px] font-medium sm:inline">{user.name.split(' ')[0]}</span>
                <svg viewBox="0 0 24 24" className="size-4 text-ink-soft" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden>
                  <path d="m6 9 6 6 6-6" />
                </svg>
              </button>
              {menu && (
                <>
                  <div className="fixed inset-0 z-30" onClick={() => setMenu(false)} aria-hidden />
                  <div role="menu" className="absolute right-0 z-40 mt-2 w-60 overflow-hidden rounded-lg bg-paper shadow-xl ring-1 ring-ink/10">
                    <div className="border-b border-ink/10 px-4 py-3">
                      <p className="font-semibold">{user.name}</p>
                      <p className="text-sm text-ink-soft">{user.position}, {user.store_name}</p>
                      <LanguageSwitch className="mt-2 self-start sm:hidden" />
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
                        className="block w-full px-4 py-2.5 text-left text-[15px] hover:bg-floor"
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
                        className="block w-full px-4 py-2.5 text-left text-[15px] hover:bg-floor"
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
                      className="block w-full px-4 py-2.5 text-left text-[15px] font-semibold text-hold hover:bg-floor"
                    >
                      Sign out
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="mx-auto max-w-6xl px-2 sm:px-4 md:hidden">{nav}</div>
      <div className="hazard-tape mt-1 h-1.5" aria-hidden />
    </header>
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
