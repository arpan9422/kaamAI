import { apiFetch, withToken } from './auth'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AskKaamAI } from './ask'
import { useScreen } from './screen'
import { JoinRequests, TeamPage } from './team'
import { StorePage } from './store'
import { ImportPage } from './importer'
import { ReorderPage } from './reorder'
import { CreditsBanner, CreditsPage, type CreditBalance } from './credits'
import { PaySupplierSheet, ReceiveSheet, UndoSheet, type ReceivePrefill } from './sheets'
import { useAuth } from './auth'
import { StockWatch, type StockRow } from './stockwatch'
import { deskPages, describe, KIND_LABEL, DeskShell, LiveDot, rupees, Stamp, Timeline, type TimelineItem } from './ui'

interface Employee {
  id: number
  name: string
  role: string
}
interface Approval {
  id: number
  status: string
  reason: string
  created_at: string
  kind: string
  summary: string
  requested_by: string | null
  /** False when it is above this person's approval limit (they see it, someone else decides). */
  can_decide?: boolean
}
interface ActivityEvent {
  id: number
  at: string
  employee_id: number | null
  tool: string
  args: Record<string, unknown>
  result: Record<string, unknown>
  status: string
}
interface Summary {
  dispatched_today: number
  dispatched_value: string
  collected_today: string
  blocked_today: number
  pending_approvals: number
  low_stock_items: number
  stock_value: string
}
interface ShipmentRow {
  shipment_id: number
  order_ref: string | null
  destination: string
  status: string
  created_at: string
  items: { name: string; quantity: number; unit: string }[]
}

const LOW = 20
const time = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
const getJSON = <T,>(url: string): Promise<T> => apiFetch(url).then((r) => r.json())

export type DeskPage = 'overview' | 'money' | 'stock' | 'reorder' | 'import' | 'insights' | 'policies' | 'team' | 'store' | 'credits'
export { deskPages }

/** The manager's desk; the page comes from the URL (/manager/:page). */
export default function Desk({ page }: { page: DeskPage }) {
  const { user, can } = useAuth()
  const managerId = user?.id ?? null
  const seeMoney = can('see_money')
  const seeCosts = can('see_costs')
  const [employees, setEmployees] = useState<Employee[]>([])
  const [summary, setSummary] = useState<Summary | null>(null)
  const [queue, setQueue] = useState<Approval[]>([])
  const [decided, setDecided] = useState<Record<number, 'approved' | 'rejected' | 'failed'>>({})
  const [activity, setActivity] = useState<ActivityEvent[]>([])
  const [stock, setStock] = useState<StockRow[]>([])
  const [balances, setBalances] = useState<{ party: string; outstanding: string }[]>([])
  const [shipments, setShipments] = useState<ShipmentRow[]>([])
  const [feed, setFeed] = useState<'connecting' | 'live' | 'error'>('connecting')
  const [problem, setProblem] = useState<string | null>(null)
  // Managers add stock straight from the desk (no approval needed for them).
  const [receiving, setReceiving] = useState<{ sku?: string; prefill?: ReceivePrefill } | null>(null)
  const [paying, setPaying] = useState<{ supplier?: string } | null>(null)
  const [undoing, setUndoing] = useState<{ id: number; summary: string } | null>(null)
  // Bumps on every live event so the money panels refresh with the floor.
  const [version, setVersion] = useState(0)
  const [credits, setCredits] = useState<CreditBalance | null>(null)
  const screen = useScreen(managerId, null)

  const decidedRef = useRef(decided)
  decidedRef.current = decided

  const refresh = useCallback(async () => {
    // Only what this position may see; the server refuses the rest anyway.
    const list = <T,>(url: string, allowed = true): Promise<T[]> =>
      allowed ? apiFetch(url).then((r) => (r.ok ? r.json() : [])) : Promise.resolve([])
    void getJSON<CreditBalance>('/api/credits/balance').then(setCredits).catch(() => {})
    const [s, q, inv, b, sh] = await Promise.all([
      getJSON<Summary>('/api/summary'),
      list<Approval>('/api/approvals'),
      list<StockRow>('/api/inventory'),
      list<{ party: string; outstanding: string }>('/api/balances', seeMoney),
      list<ShipmentRow>('/api/shipments?limit=8'),
    ])
    setSummary(s)
    setQueue((prev) => {
      // Keep just-decided cards on screen briefly so the stamp can land.
      const keep = prev.filter((a) => !q.some((x) => x.id === a.id) && a.id in decidedRef.current)
      return [...q, ...keep].sort((x, y) => x.id - y.id)
    })
    setStock(inv)
    setBalances(b)
    setShipments(sh)
  }, [seeMoney])
  useEffect(() => {
    getJSON<Employee[]>('/api/employees').then(setEmployees)
    // (Re)load everything: on first open and whenever the live stream reconnects,
    // so nothing published while disconnected is missed.
    const resync = () => {
      getJSON<ActivityEvent[]>('/api/activity?limit=40').then(setActivity)
      void refresh()
    }
    resync()
    const poll = window.setInterval(() => void refresh(), 20000)

    let timer: number | undefined
    const es = new EventSource(withToken('/api/events'))
    es.onopen = () => {
      setFeed('live')
      resync()
    }
    es.onerror = () => setFeed('error')
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data)
      if (ev.type === 'credits' && ev.credits) setCredits(ev.credits)
      if (ev.type === 'activity') setActivity((prev) => (prev.some((a) => a.id === ev.id) ? prev : [ev, ...prev].slice(0, 60)))
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        void refresh()
        setVersion((v) => v + 1)
      }, 250)
    }
    return () => {
      es.close()
      window.clearTimeout(timer)
      window.clearInterval(poll)
    }
  }, [refresh])

  const names = useMemo(() => Object.fromEntries(employees.map((e) => [e.id, e.name.split(' ')[0]])), [employees])

  async function decide(a: Approval, approve: boolean) {
    if (!managerId) return
    setProblem(null)
    const r = await apiFetch(`/api/approvals/${a.id}/decision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approver_id: managerId, approve }),
    })
    const body = await r.json()
    if (!r.ok) {
      setProblem(body.detail ?? 'Could not save the decision.')
      void refresh()
      return
    }
    setDecided((d) => ({ ...d, [a.id]: body.status }))
    window.setTimeout(() => {
      setQueue((q) => q.filter((x) => x.id !== a.id))
      setDecided(({ [a.id]: _, ...rest }) => rest)
    }, 2600)
    void refresh()
  }

  const pending = queue.filter((a) => !(a.id in decided))
  const timeline: TimelineItem[] = activity.map((e) => ({
    id: e.id,
    ...describe(e.tool, e.args, e.result),
    who: e.employee_id ? names[e.employee_id] : undefined,
    at: time(e.at),
    title: JSON.stringify(e.args),
  }))

  return (
    <DeskShell page={page} status={<LiveDot state={feed} label={feed === 'live' ? 'Live' : feed === 'error' ? 'Reconnecting' : 'Connecting'} />}>

      <main className="mx-auto w-full max-w-6xl px-4 pt-6 pb-28 sm:px-6 lg:px-10 lg:pt-8">
        {page !== 'credits' && <CreditsBanner b={credits} />}
        {page === 'overview' && (
          <>
        {summary && <TodayRow s={summary} />}
        <div className="h-6" />
        <div className="mt-2 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <div className="flex flex-col gap-10">
            {can('manage_team') && <JoinRequests version={version} />}
            <section aria-label="Waiting for your decision">
              <h2 className="mb-3 flex items-baseline gap-3 text-xl font-semibold">
                Waiting for you
                {pending.length > 0 && (
                  <span className="rounded-full bg-hazard px-2.5 text-[15px] font-semibold text-on-hazard tabular-nums">{pending.length}</span>
                )}
              </h2>
              {problem && <p className="mb-3 border-l-4 border-hold bg-paper px-4 py-3 text-[15px]">{problem}</p>}
              {queue.length === 0 ? (
                <p className="rounded-sm border-2 border-dashed border-ink/20 px-5 py-6 text-[17px] leading-snug text-ink-soft">
                  Nothing to approve. When someone on the floor confirms an action above the limits, it lands here right away.
                </p>
              ) : (
                <div className="flex flex-col gap-5">
                  {queue.map((a) => (
                    <ApprovalSlip key={a.id} a={a} outcome={decided[a.id]} onDecide={(ok) => void decide(a, ok)} />
                  ))}
                </div>
              )}
            </section>

            <section aria-label="On the floor now">
              <h2 className="mb-3 text-xl font-semibold">On the floor now</h2>
              <Timeline items={timeline} max="max-h-[480px]" empty="Every lookup, draft, save and block from the floor shows up here as it happens." />
            </section>
          </div>
          <div className="flex flex-col gap-10">
            <StockWatch compact rows={stock} low={LOW} limit={8} stockValue={summary?.stock_value} onAdd={(sku) => setReceiving(sku ? { sku } : {})} />

            <section aria-label="Latest shipments">
              <h2 className="mb-3 text-xl font-semibold">Latest shipments</h2>
              {shipments.length === 0 ? (
                <p className="text-[17px] text-ink-soft">No shipments yet today.</p>
              ) : (
                <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
                  {shipments.map((s) => (
                    <li key={s.shipment_id} className="py-2.5 text-[16px] leading-snug">
                      <div className="flex justify-between gap-3">
                        <span className="font-semibold">
                          #{s.shipment_id} to {s.destination}
                        </span>
                        <span className="text-ink-soft">{s.status}</span>
                      </div>
                      <div className="text-[15px] text-ink-soft">
                        {s.order_ref ? `Order ${s.order_ref}: ` : ''}
                        {s.items.map((i) => `${i.quantity} ${i.unit} ${i.name}`).join(', ')}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
          </>
        )}
        {page === 'money' && (
          <>
        <div className="mt-2 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,6fr)_minmax(0,6fr)]">
          <div className="flex flex-col gap-10">
            {seeCosts ? <ProfitAndLoss version={version} /> : <p className="text-[17px] text-ink-soft">Profit and costs are not part of your position.</p>}
          </div>
          <div className="flex flex-col gap-10">
            {seeMoney && <section aria-label="Customer balances">
              <h2 className="mb-3 text-xl font-semibold">Who owes money</h2>
              <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
                {balances.map((b) => (
                  <li key={b.party} className="flex justify-between gap-3 py-2.5 text-[16px]">
                    <span>{b.party}</span>
                    <span className="font-semibold tabular-nums">{rupees(b.outstanding)}</span>
                  </li>
                ))}
              </ul>
            </section>}

            {seeMoney && <Suppliers version={version} onPay={(supplier) => setPaying({ supplier })} />}

            {seeCosts && <RecentPurchases version={version} />}
          </div>
        </div>
          </>
        )}
        {page === 'stock' && (
          <>
        <div className="mt-2">
          <StockWatch rows={stock} low={LOW} stockValue={summary?.stock_value} onAdd={(sku) => setReceiving(sku ? { sku } : {})} />
        </div>
        <div className="mt-10 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,6fr)_minmax(0,6fr)]">
          <div className="flex flex-col gap-10">
            <RecentChanges version={version} names={names} onUndo={(c) => setUndoing({ id: c.id, summary: c.summary })} />
          </div>
          <div className="flex flex-col gap-10">
            {seeCosts && <RecentPurchases version={version} />}

            <section aria-label="Latest shipments">
              <h2 className="mb-3 text-xl font-semibold">Latest shipments</h2>
              {shipments.length === 0 ? (
                <p className="text-[17px] text-ink-soft">No shipments yet today.</p>
              ) : (
                <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
                  {shipments.map((s) => (
                    <li key={s.shipment_id} className="py-2.5 text-[16px] leading-snug">
                      <div className="flex justify-between gap-3">
                        <span className="font-semibold">
                          #{s.shipment_id} to {s.destination}
                        </span>
                        <span className="text-ink-soft">{s.status}</span>
                      </div>
                      <div className="text-[15px] text-ink-soft">
                        {s.order_ref ? `Order ${s.order_ref}: ` : ''}
                        {s.items.map((i) => `${i.quantity} ${i.unit} ${i.name}`).join(', ')}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
          </>
        )}
        {page === 'insights' && (
          <>
        <div className="mt-2 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <div className="flex flex-col gap-10">
            <FloorAnalytics version={version} />
          </div>
          <div className="flex flex-col gap-10">
            <section aria-label="On the floor now">
              <h2 className="mb-3 text-xl font-semibold">On the floor now</h2>
              <Timeline items={timeline} max="max-h-[480px]" empty="Every lookup, draft, save and block from the floor shows up here as it happens." />
            </section>
          </div>
        </div>
          </>
        )}
        {page === 'team' && <TeamPage version={version} />}
        {page === 'store' && <StorePage />}
        {page === 'credits' && <CreditsPage version={version} />}
        {page === 'import' && <ImportPage canStock={can('manage_store') || seeCosts} canKhata={can('manage_store') || seeMoney} />}
        {page === 'reorder' && <ReorderPage onReceive={(prefill) => setReceiving({ prefill })} />}
        {page === 'policies' && (
          <>
        <div className="max-w-2xl">
            <PolicyDocs managerId={managerId} />
        </div>
          </>
        )}
      </main>
      {receiving && <ReceiveSheet screen={screen} employeeId={managerId} sku={receiving.sku} prefill={receiving.prefill} onClose={() => setReceiving(null)} />}
      <AskKaamAI managerId={managerId} managerName={user?.name.split(' ')[0] ?? 'You'} />
      {undoing && <UndoSheet screen={screen} target={undoing} onClose={() => setUndoing(null)} />}
      {paying && <PaySupplierSheet screen={screen} supplier={paying.supplier} onClose={() => setPaying(null)} />}
    </DeskShell>
  )
}

function TodayRow({ s }: { s: Summary }) {
  const cells: { value: string; label: string; alert?: boolean }[] = [
    { value: String(s.dispatched_today), label: 'shipments out today' },
    { value: rupees(s.dispatched_value), label: 'dispatched value' },
    { value: rupees(s.collected_today), label: 'collected today' },
    { value: String(s.blocked_today), label: 'stopped by rules', alert: s.blocked_today > 0 },
    { value: String(s.low_stock_items), label: 'items running low', alert: s.low_stock_items > 0 },
  ]
  return (
    <section aria-label="Today" className="grid grid-cols-2 border-y-2 border-ink sm:grid-cols-5">
      {cells.map((c, i) => (
        <div key={c.label} className={`px-3 py-3 ${i > 0 ? 'sm:border-l sm:border-ink/15' : ''}`}>
          <div className={`text-[26px] leading-tight font-semibold tabular-nums ${c.alert ? 'text-hold' : ''}`}>{c.value}</div>
          <div className="text-[15px] text-ink-soft">{c.label}</div>
        </div>
      ))}
    </section>
  )
}

function ApprovalSlip({ a, outcome, onDecide }: { a: Approval; outcome?: 'approved' | 'rejected' | 'failed'; onDecide: (approve: boolean) => void }) {
  const [busy, setBusy] = useState(false)
  return (
    <article className="relative overflow-hidden rounded-b-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]">
      <div className="perforated h-2.5" aria-hidden />
      <div className="px-5 pt-3 pb-5 sm:px-6">
        <header className="flex items-baseline justify-between gap-3 border-b border-ink/15 pb-2 text-[15px]">
          <span className="font-semibold">
            {KIND_LABEL[a.kind] ?? 'Request'} from {a.requested_by ?? 'the floor'}
          </span>
          <span className="text-ink-soft tabular-nums">{time(a.created_at)}</span>
        </header>
        <p className="mt-3 text-[21px] leading-snug font-medium">{a.summary}</p>
        <p className="mt-2 text-[16px] text-ink-soft">
          <span className="font-semibold text-ink">Why it needs you:</span> {a.reason}
        </p>
        {!outcome && a.can_decide === false && (
          <p className="mt-4 text-[16px] text-ink-soft">Above your approval limit. Someone with a higher limit decides this one.</p>
        )}
        {!outcome && a.can_decide !== false && (
          <div className="mt-4 flex gap-3">
            <button
              disabled={busy}
              onClick={() => {
                setBusy(true)
                onDecide(true)
              }}
              className="rounded-lg bg-ink px-6 py-2.5 text-[17px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50"
            >
              Approve
            </button>
            <button
              disabled={busy}
              onClick={() => {
                setBusy(true)
                onDecide(false)
              }}
              className="rounded-lg border-2 border-hold px-5 py-2 text-[17px] font-semibold text-hold focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50"
            >
              Reject
            </button>
          </div>
        )}
        {outcome && (
          <p className="mt-4 pr-44 text-[16px] text-ink-soft">
            {outcome === 'approved' ? 'Done. The employee is being told now.' : outcome === 'rejected' ? 'Rejected. The employee is being told now.' : 'Approved, but the rules stopped it (stock may have changed).'}
          </p>
        )}
      </div>
      {outcome && (
        <span className="absolute right-4 bottom-4">
          <Stamp text={outcome === 'approved' ? 'APPROVED' : outcome === 'rejected' ? 'REJECTED' : 'HOLD'} tone={outcome === 'approved' ? 'stamp' : 'hold'} />
        </span>
      )}
    </article>
  )
}

/* ---------------------------------------------------------------- money: P&L, purchases, suppliers */

interface Pnl {
  period: 'today' | 'week' | 'month' | '30d'
  sales: string
  cost_of_goods: string
  gross_profit: string
  gross_margin_pct: number | null
  expenses: string
  net_profit: string
  net_margin_pct: number | null
  stock_bought: string
  by_product: { name: string; quantity: number; unit: string; revenue: string; profit: string; margin_pct: number | null }[]
}

export function ProfitAndLoss({ version }: { version: number }) {
  const [period, setPeriod] = useState<Pnl['period']>('30d')
  const [pnl, setPnl] = useState<Pnl | null>(null)
  useEffect(() => {
    getJSON<Pnl>(`/api/pnl?period=${period}`).then(setPnl)
  }, [period, version])

  const net = Number(pnl?.net_profit ?? 0)
  const rows: [string, string, string?][] = pnl
    ? [
        ['Sales', rupees(pnl.sales)],
        ['Cost of goods sold', `− ${rupees(pnl.cost_of_goods)}`],
        ['Gross profit', rupees(pnl.gross_profit), pnl.gross_margin_pct != null ? `${pnl.gross_margin_pct}% margin` : undefined],
        ['Expenses', `− ${rupees(pnl.expenses)}`],
      ]
    : []

  return (
    <section aria-label="Profit and loss">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Profit &amp; loss</h2>
        <div className="flex rounded-full bg-floor-deep p-0.5 text-[14px]" role="group" aria-label="Period">
          {(['today', 'week', 'month', '30d'] as const).map((p) => (
            <button key={p} aria-pressed={period === p} onClick={() => setPeriod(p)} className={`rounded-full px-3 py-1 font-medium ${period === p ? 'bg-paper shadow-sm' : 'text-ink-soft'}`}>
              {{ today: 'Today', week: 'This week', month: 'This month', '30d': '30 days' }[p]}
            </button>
          ))}
        </div>
      </div>
      {pnl && (
        <div className="bg-paper px-4 py-3">
          <dl className="flex flex-col">
            {rows.map(([label, value, note]) => (
              <div key={label} className="flex items-baseline justify-between gap-3 border-b border-ink/10 py-2 text-[16px]">
                <dt>
                  {label}
                  {note && <span className="ml-2 text-sm text-ink-soft">{note}</span>}
                </dt>
                <dd className="tabular-nums">{value}</dd>
              </div>
            ))}
            <div className="flex items-baseline justify-between gap-3 pt-3">
              <dt className="text-[18px] font-semibold">
                Net {net < 0 ? 'loss' : 'profit'}
                {pnl.net_margin_pct != null && <span className="ml-2 text-sm font-normal text-ink-soft">{pnl.net_margin_pct}% of sales</span>}
              </dt>
              <dd className={`text-[26px] font-semibold tabular-nums ${net < 0 ? 'text-hold' : 'text-go'}`}>{rupees(Math.abs(net))}</dd>
            </div>
          </dl>
          {pnl.by_product.length > 0 && (
            <div className="mt-4">
              <h3 className="text-[15px] font-semibold text-ink-soft">Best earners</h3>
              <ul className="mt-1 flex flex-col">
                {pnl.by_product.slice(0, 4).map((p) => (
                  <li key={p.name} className="flex justify-between gap-3 py-1 text-[15px]">
                    <span className="min-w-0 truncate">{p.name}</span>
                    <span className="shrink-0 tabular-nums">
                      {rupees(p.profit)}
                      <span className="ml-1 text-ink-soft">({p.margin_pct ?? 0}%)</span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="mt-3 text-sm text-ink-soft">
            Cost of goods uses each item's average purchase cost when it left the warehouse. Stock bought in this period: {rupees(pnl.stock_bought)}.
          </p>
        </div>
      )}
    </section>
  )
}

interface PurchaseRow {
  id: number
  product: string
  unit: string
  quantity: number
  unit_cost: string
  total_cost: string
  supplier: string | null
  bill_ref: string | null
  bill_url: string | null
  created_at: string
  change_pct: number | null
}

export function RecentPurchases({ version }: { version: number }) {
  const [rows, setRows] = useState<PurchaseRow[]>([])
  useEffect(() => {
    getJSON<PurchaseRow[]>('/api/purchases?limit=8').then(setRows)
  }, [version])
  return (
    <section aria-label="Recent purchases">
      <h2 className="mb-3 text-xl font-semibold">Recent purchases</h2>
      <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
        {rows.map((p) => {
          const up = (p.change_pct ?? 0) > 0.5
          const down = (p.change_pct ?? 0) < -0.5
          return (
            <li key={p.id} className="py-2.5 text-[16px] leading-snug">
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0">
                  {p.quantity} {p.unit} {p.product}
                </span>
                <span className="shrink-0 tabular-nums">
                  {rupees(p.unit_cost)}/{p.unit}
                </span>
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[14px] text-ink-soft">
                <span>
                  {p.supplier ?? 'No supplier'}, {time(p.created_at)}
                </span>
                {(up || down) && (
                  <span className={`rounded-full px-2 py-0.5 text-[13px] font-semibold ${up ? 'bg-hold/15 text-hold' : 'bg-go/15 text-go'}`}>
                    {up ? '+' : '−'}
                    {Math.abs(p.change_pct ?? 0).toFixed(0)}% vs last
                  </span>
                )}
                {p.bill_url && (
                  <a href={withToken(p.bill_url)} target="_blank" rel="noreferrer" className="font-semibold text-ink underline">
                    Bill{p.bill_ref ? ` ${p.bill_ref}` : ''}
                  </a>
                )}
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function Suppliers({ version, onPay }: { version: number; onPay: (supplier?: string) => void }) {
  const [rows, setRows] = useState<{ supplier: string; we_owe: string }[]>([])
  useEffect(() => {
    getJSON<{ supplier: string; we_owe: string }[]>('/api/payables').then(setRows)
  }, [version])
  const total = rows.reduce((s, r) => s + Number(r.we_owe), 0)
  return (
    <section aria-label="We owe suppliers">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 className="text-xl font-semibold">We owe suppliers</h2>
        <span className="text-[16px] font-semibold tabular-nums">{rupees(total)}</span>
      </div>
      <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
        {rows.map((r) => (
          <li key={r.supplier} className="flex items-center justify-between gap-3 py-2">
            <span className="min-w-0 truncate text-[16px]">{r.supplier}</span>
            <span className="flex shrink-0 items-center gap-3">
              <span className="font-semibold tabular-nums">{rupees(r.we_owe)}</span>
              {Number(r.we_owe) > 0 && (
                <button onClick={() => onPay(r.supplier)} className="rounded-lg border-2 border-ink/20 px-3 py-1 text-[14px] font-semibold hover:border-ink">
                  Pay
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/* ---------------------------------------------------------------- floor analytics */

interface Analytics {
  days: number
  daily: { date: string; saved: number; blocked: number; requests: number; lookups: number }[]
  totals: { saved: number; blocked: number; requests: number; lookups: number }
  channel: { voice: number; screen: number; voice_pct: number | null }
  approvals: { approved: number; rejected: number; pending: number; failed: number }
  block_reasons: { reason: string; count: number }[]
  top_products: { name: string; unit: string; quantity: number }[]
  people: { name: string; saved: number; blocked: number }[]
}

const SAVED = 'var(--color-go)'
const BLOCKED = 'var(--color-hold)' // (hatched: second cue for colour-blind readers)

function DailyChart({ daily }: { daily: Analytics['daily'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 560
  const H = 150
  const padL = 26
  const padB = 20
  const max = Math.max(4, ...daily.map((d) => d.saved + d.blocked))
  const step = Math.ceil(max / 3)
  const top = step * 3
  const slot = (W - padL) / daily.length
  const bw = Math.min(26, slot * 0.62)
  const y = (v: number) => (H - padB) * (1 - v / top)
  const label = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  const h = hover != null ? daily[hover] : null

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Saved and blocked actions per day">
        <defs>
          <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="5" height="5" fill={BLOCKED} />
            <line x1="0" y1="0" x2="0" y2="5" stroke="var(--color-paper)" strokeWidth="1.6" opacity="0.55" />
          </pattern>
        </defs>
        {[0, step, step * 2, top].map((v) => (
          <g key={v}>
            <line x1={padL} x2={W} y1={y(v)} y2={y(v)} stroke="rgb(28 36 51 / 0.1)" />
            <text x={padL - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
              {v}
            </text>
          </g>
        ))}
        {daily.map((d, i) => {
          const x = padL + i * slot + (slot - bw) / 2
          const savedTop = y(d.saved)
          const blockedTop = y(d.saved + d.blocked)
          const gap = d.saved && d.blocked ? 2 : 0
          return (
            <g key={d.date} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              {/* Hit target bigger than the bar. */}
              <rect x={padL + i * slot} y={0} width={slot} height={H - padB} fill="transparent" />
              {d.saved > 0 && (
                <path d={roundTop(x, savedTop, bw, H - padB - savedTop, d.blocked ? 0 : 4)} fill={SAVED} opacity={hover == null || hover === i ? 1 : 0.45} />
              )}
              {d.blocked > 0 && (
                <path d={roundTop(x, blockedTop, bw, savedTop - blockedTop - gap, 4)} fill="url(#hatch)" opacity={hover == null || hover === i ? 1 : 0.45} />
              )}
              {(i % 3 === 0 || i === daily.length - 1) && (
                <text x={x + bw / 2} y={H - 5} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
                  {i === daily.length - 1 ? 'Today' : label(d.date)}
                </text>
              )}
            </g>
          )
        })}
      </svg>
      {h && hover != null && (
        <div
          className="pointer-events-none absolute top-0 rounded-md bg-ink px-3 py-2 text-[13px] leading-snug text-paper shadow-lg"
          style={{ left: `${((padL + hover * slot + slot / 2) / W) * 100}%`, transform: 'translateX(-50%)' }}
        >
          <b>{hover === daily.length - 1 ? 'Today' : label(h.date)}</b>
          <div>{h.saved} saved</div>
          <div>{h.blocked} stopped by rules</div>
          <div className="text-paper/70">{h.lookups} lookups</div>
        </div>
      )}
      <table className="sr-only">
        <caption>Saved and blocked actions per day</caption>
        <thead>
          <tr>
            <th>Date</th>
            <th>Saved</th>
            <th>Blocked</th>
          </tr>
        </thead>
        <tbody>
          {daily.map((d) => (
            <tr key={d.date}>
              <td>{d.date}</td>
              <td>{d.saved}</td>
              <td>{d.blocked}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** A bar anchored to the baseline with a rounded data end (top). */
function roundTop(x: number, y: number, w: number, h: number, r: number): string {
  if (h <= 0) return ''
  const rr = Math.min(r, h, w / 2)
  return `M${x},${y + h} V${y + rr} Q${x},${y} ${x + rr},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h} Z`
}

function RankBars({ rows, unit }: { rows: { label: string; value: number; suffix?: string }[]; unit?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="flex flex-col gap-1.5">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 text-[14px]">
          <span className="truncate">{r.label}</span>
          <span className="tabular-nums">
            {r.value}
            {r.suffix ?? unit ?? ''}
          </span>
          <span className="col-span-2 h-1.5 overflow-hidden rounded-full bg-ink/10" aria-hidden>
            <span className="block h-full rounded-full bg-ink/70" style={{ width: `${(r.value / max) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  )
}

export function FloorAnalytics({ version }: { version: number }) {
  const [a, setA] = useState<Analytics | null>(null)
  useEffect(() => {
    getJSON<Analytics>('/api/analytics?days=14').then(setA)
  }, [version])
  if (!a) return null
  const voicePct = a.channel.voice_pct
  return (
    <section aria-label="Floor analytics">
      <h2 className="mb-3 text-xl font-semibold">How the floor is working</h2>
      <div className="bg-paper px-4 py-4">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-3">
          <p className="text-[15px]">
            <b className="tabular-nums">{a.totals.saved}</b> saved, <b className="tabular-nums">{a.totals.blocked}</b> stopped by rules,{' '}
            <b className="tabular-nums">{a.totals.lookups}</b> lookups in {a.days} days
          </p>
          <div className="flex items-center gap-3 text-[13px] text-ink-soft" aria-hidden>
            <span className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-sm" style={{ background: SAVED }} />
              Saved
            </span>
            <span className="flex items-center gap-1.5">
              <svg className="size-2.5" viewBox="0 0 10 10">
                <rect width="10" height="10" fill="url(#hatch)" />
              </svg>
              Blocked
            </span>
          </div>
        </div>
        <DailyChart daily={a.daily} />

        {voicePct != null && (
          <div className="mt-5">
            <div className="flex justify-between text-[14px]">
              <span>
                <b>{voicePct}%</b> by voice ({a.channel.voice})
              </span>
              <span>
                <b>{100 - voicePct}%</b> by tapping ({a.channel.screen})
              </span>
            </div>
            <div className="mt-1.5 flex h-2.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
              <span className="rounded-l-full" style={{ width: `${voicePct}%`, background: 'var(--color-stamp)' }} />
              <span className="flex-1 rounded-r-full" style={{ background: 'var(--color-hazard-deep)' }} />
            </div>
          </div>
        )}

        <div className="mt-5 grid gap-5 sm:grid-cols-2">
          <div>
            <h3 className="mb-2 text-[15px] font-semibold text-ink-soft">Why things were stopped</h3>
            {a.block_reasons.length ? (
              <RankBars rows={a.block_reasons.map((r) => ({ label: r.reason, value: r.count }))} />
            ) : (
              <p className="text-[14px] text-ink-soft">Nothing stopped.</p>
            )}
          </div>
          <div>
            <h3 className="mb-2 text-[15px] font-semibold text-ink-soft">Most moved</h3>
            <RankBars rows={a.top_products.slice(0, 5).map((p) => ({ label: p.name.replace(/\s*\(.*\)$/, ''), value: p.quantity, suffix: ` ${p.unit}` }))} />
          </div>
        </div>

        <div className="mt-5 flex flex-wrap gap-x-6 gap-y-1 border-t border-ink/10 pt-3 text-[14px]">
          <span>
            Approvals: <b>{a.approvals.approved}</b> approved, <b>{a.approvals.rejected}</b> rejected
            {a.approvals.pending ? `, ${a.approvals.pending} waiting` : ''}
          </span>
          {a.people.map((p) => (
            <span key={p.name}>
              {p.name}: <b className="tabular-nums">{p.saved}</b> saved
            </span>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- recent changes (undo) */

interface Change {
  id: number
  kind: string
  summary: string
  status: string
  employee_id: number | null
  resolved_at: string | null
  result: Record<string, unknown> | null
}

const UNDOABLE = new Set(['create_shipment', 'update_dispatch_status', 'record_delivery', 'record_payment', 'record_expense', 'pay_supplier', 'receive_stock'])

export function RecentChanges({ version, names, onUndo }: { version: number; names: Record<number, string>; onUndo: (c: Change) => void }) {
  const mayUndo = useAuth().can('undo')
  const [rows, setRows] = useState<Change[]>([])
  useEffect(() => {
    getJSON<Change[]>('/api/pending-actions?status=committed,reversed&limit=40').then((list) =>
      setRows(list.filter((c) => UNDOABLE.has(c.kind)).slice(0, 10)),
    )
  }, [version])
  const week = Date.now() - 7 * 86400000
  return (
    <section aria-label="Recent changes">
      <h2 className="mb-1 text-xl font-semibold">Recent changes</h2>
      <p className="mb-3 text-[14px] text-ink-soft">Undo puts stock and money back with reversing entries. Nothing is deleted.</p>
      {rows.length === 0 ? (
        <p className="text-[16px] text-ink-soft">Nothing saved yet.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
          {rows.map((c) => {
            const reversed = c.status === 'reversed'
            const canUndo = mayUndo && !reversed && c.resolved_at && new Date(c.resolved_at).getTime() > week
            return (
              <li key={c.id} className="flex items-start justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className={`block text-[15px] leading-snug ${reversed ? 'text-ink-soft line-through' : ''}`}>{c.summary}</span>
                  <span className="text-[13px] text-ink-soft">
                    {c.employee_id ? names[c.employee_id] : 'Someone'}
                    {c.resolved_at ? `, ${time(c.resolved_at)}` : ''}
                    {reversed ? ' · undone' : ''}
                  </span>
                </span>
                {canUndo && (
                  <button onClick={() => onUndo(c)} className="shrink-0 rounded-lg border-2 border-hold/60 px-3 py-1 text-[14px] font-semibold text-hold hover:border-hold">
                    Undo
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- policy documents */

export function PolicyDocs({ managerId }: { managerId: number | null }) {
  const [docs, setDocs] = useState<{ slug: string; title: string; passages: number }[]>([])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const load = () => getJSON<{ slug: string; title: string; passages: number }[]>('/api/sops').then(setDocs)
  useEffect(() => {
    void load()
  }, [])

  async function upload(file: File | undefined) {
    if (!file || !managerId) return
    setBusy(true)
    setNote(null)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('employee_id', String(managerId))
      const r = await apiFetch('/api/sops', { method: 'POST', body: form })
      const data = await r.json().catch(() => ({ detail: 'The server did not answer.' }))
      if (!r.ok) throw new Error(data.detail)
      setNote(`Added “${data.title}”: ${data.passages} sections the agent can now answer from.`)
      void load()
    } catch (e) {
      setNote((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-label="Policy documents">
      <div className="mb-1 flex items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Policy documents</h2>
        <label className="cursor-pointer rounded-lg bg-ink px-4 py-2 text-[15px] font-semibold text-paper">
          {busy ? 'Reading…' : 'Add SOP'}
          <input type="file" accept=".pdf,.md,.txt" className="sr-only" disabled={busy} onChange={(e) => void upload(e.target.files?.[0])} />
        </label>
      </div>
      <p className="mb-3 text-[14px] text-ink-soft">The agent answers rule questions only from these, and names the source.</p>
      {note && <p className="mb-2 border-l-4 border-stamp bg-paper px-3 py-2 text-[14px]">{note}</p>}
      <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
        {docs.map((d) => (
          <li key={d.slug} className="flex justify-between gap-3 py-2 text-[15px]">
            <span>{d.title}</span>
            <span className="text-ink-soft">{d.passages} sections</span>
          </li>
        ))}
        {docs.length === 0 && <li className="py-2 text-[15px] text-ink-soft">No documents yet.</li>}
      </ul>
    </section>
  )
}
