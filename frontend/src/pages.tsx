// Floor pages next to the conversation: the worker's own shipments and the stock list.
import { useEffect, useMemo, useState } from 'react'
import { getJSON } from './screen'

const time = (iso: string) =>
  new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/* ---------------------------------------------------------------- my shipments */

interface ShipmentRow {
  shipment_id: number
  order_ref: string | null
  destination: string
  status: string
  created_at: string
  dispatched_at: string | null
  items: { name: string; quantity: number; unit: string }[]
  delivery: { outcome: string; remarks: string | null; at: string } | null
}
interface Request {
  id: number
  kind: string
  summary: string
  status: string
  created_at: string
  approval: { status: string; reason: string } | null
}

const STATUS: Record<string, { label: string; cls: string }> = {
  created: { label: 'Packed', cls: 'bg-hazard/30 text-ink' },
  dispatched: { label: 'On the way', cls: 'bg-stamp/15 text-stamp' },
  delivered: { label: 'Delivered', cls: 'bg-go/15 text-go' },
  failed: { label: 'Not delivered', cls: 'bg-hold/15 text-hold' },
  cancelled: { label: 'Cancelled', cls: 'bg-ink/10 text-ink-soft' },
}

export type ShipmentAction = 'dispatch' | 'cancel' | 'delivered' | 'failed'

export function MyShipments(props: { employeeId: number | null; version: number; onAction: (id: number, a: ShipmentAction) => void }) {
  const { employeeId, version, onAction } = props
  const [rows, setRows] = useState<ShipmentRow[] | null>(null)
  const [requests, setRequests] = useState<Request[]>([])
  const [filter, setFilter] = useState<'active' | 'all'>('active')

  useEffect(() => {
    if (!employeeId) return
    getJSON<ShipmentRow[]>(`/api/shipments?created_by=${employeeId}&limit=50`).then(setRows)
    getJSON<Request[]>(`/api/pending-actions?employee_id=${employeeId}&status=awaiting_approval&limit=10`).then(setRequests)
  }, [employeeId, version])

  const shown = useMemo(
    () => (rows ?? []).filter((s) => filter === 'all' || s.status === 'created' || s.status === 'dispatched'),
    [rows, filter],
  )

  return (
    <section aria-label="My shipments" className="flex flex-col gap-6">
      {requests.length > 0 && (
        <div>
          <h3 className="mb-2 text-[17px] font-semibold">Waiting for the manager</h3>
          <ul className="flex flex-col gap-2">
            {requests.map((r) => (
              <li key={r.id} className="border-l-4 border-hazard-deep bg-paper px-4 py-3">
                <p className="text-[16px] leading-snug">{r.summary}</p>
                {r.approval && <p className="mt-1 text-sm text-ink-soft">{r.approval.reason}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          <h3 className="text-[17px] font-semibold">Shipments you made</h3>
          <div className="flex rounded-full bg-floor-deep p-0.5 text-[14px]" role="group" aria-label="Show">
            {(['active', 'all'] as const).map((f) => (
              <button
                key={f}
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className={`rounded-full px-3 py-1 font-medium ${filter === f ? 'bg-paper shadow-sm' : 'text-ink-soft'}`}
              >
                {f === 'active' ? 'Still moving' : 'All'}
              </button>
            ))}
          </div>
        </div>
        {rows === null ? (
          <p className="text-ink-soft">Loading…</p>
        ) : shown.length === 0 ? (
          <p className="text-[17px] text-ink-soft">
            {filter === 'active' ? 'Nothing on the move right now.' : 'No shipments yet. Say “Order 4521 dispatch karo” or tap Dispatch an order.'}
          </p>
        ) : (
          <ul className="flex flex-col gap-3">
            {shown.map((s) => {
              const st = STATUS[s.status] ?? { label: s.status, cls: 'bg-ink/10' }
              return (
                <li key={s.shipment_id} className="bg-paper px-4 py-3 shadow-[0_1px_0_rgb(28_36_51/0.1)]">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-[17px] font-semibold">
                      #{s.shipment_id} to {s.destination}
                    </span>
                    <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-[14px] font-semibold ${st.cls}`}>{st.label}</span>
                  </div>
                  <p className="mt-1 text-[16px] leading-snug">
                    {s.items.map((i) => `${i.quantity} ${i.unit} ${i.name}`).join(', ')}
                  </p>
                  <p className="mt-1 text-sm text-ink-soft">
                    {s.order_ref ? `Order ${s.order_ref}, ` : ''}made {time(s.created_at)}
                    {s.delivery?.remarks ? `. ${s.delivery.remarks}` : ''}
                  </p>
                  {(s.status === 'created' || s.status === 'dispatched') && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {s.status === 'created' ? (
                        <>
                          <RowButton onClick={() => onAction(s.shipment_id, 'dispatch')}>Dispatch now</RowButton>
                          <RowButton subtle onClick={() => onAction(s.shipment_id, 'cancel')}>Cancel</RowButton>
                        </>
                      ) : (
                        <>
                          <RowButton onClick={() => onAction(s.shipment_id, 'delivered')}>Mark delivered</RowButton>
                          <RowButton subtle onClick={() => onAction(s.shipment_id, 'failed')}>Not delivered</RowButton>
                        </>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}

function RowButton({ children, onClick, subtle }: { children: string; onClick: () => void; subtle?: boolean }) {
  return (
    <button
      onClick={onClick}
      className={`rounded-lg px-4 py-2 text-[15px] font-semibold focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard ${
        subtle ? 'border-2 border-ink/20 text-ink' : 'bg-ink text-paper'
      }`}
    >
      {children}
    </button>
  )
}

/* ---------------------------------------------------------------- stock */

interface StockRow {
  sku: string
  name: string
  unit: string
  on_hand: number
  reserved: number
  available: number
}

const LOW = 20

export function StockPage({ version, onReceive }: { version: number; onReceive: (sku?: string) => void }) {
  const [rows, setRows] = useState<StockRow[]>([])
  const [q, setQ] = useState('')

  useEffect(() => {
    getJSON<StockRow[]>('/api/inventory').then(setRows)
  }, [version])

  const shown = rows
    .filter((r) => !q || `${r.name} ${r.sku}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => a.name.localeCompare(b.name))

  return (
    <section aria-label="Stock" className="flex flex-col gap-3">
      <div className="flex gap-2">
        <label className="sr-only" htmlFor="stock-search">
          Search stock
        </label>
        <input
          id="stock-search"
          className="min-w-0 flex-1 rounded-lg border-2 border-ink/15 bg-paper px-3 py-2.5 text-[16px] outline-none focus:border-ink"
          placeholder="Search: rice, atta, oil…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button onClick={() => onReceive()} className="rounded-lg bg-ink px-4 text-[15px] font-semibold text-paper">
          Stock aaya
        </button>
      </div>
      <ul className="flex flex-col divide-y divide-ink/10 bg-paper">
        {shown.map((r) => {
          const low = r.available < LOW
          return (
            <li key={r.sku} className="flex items-center gap-3 px-4 py-2.5">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[16px]">{r.name}</span>
                {r.reserved > 0 && <span className="text-sm text-ink-soft">{r.reserved} packed, waiting to go</span>}
              </span>
              <span className={`text-right text-[16px] tabular-nums ${low ? 'font-semibold text-hold' : ''}`}>
                {r.available} {r.unit}
              </span>
              <button
                onClick={() => onReceive(r.sku)}
                aria-label={`Add stock for ${r.name}`}
                className="grid size-9 shrink-0 place-items-center rounded-full border-2 border-ink/20 text-xl leading-none font-semibold hover:border-ink"
              >
                +
              </button>
            </li>
          )
        })}
        {shown.length === 0 && <li className="px-4 py-3 text-ink-soft">Nothing matches “{q}”.</li>}
      </ul>
    </section>
  )
}
