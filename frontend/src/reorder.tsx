// Reorder: what to buy this week, from whom, and why. The numbers come from sales and stock;
// Gemini (with Google Search) may raise or lower one for a festival or a price change and
// says why. The owner edits and approves; sending the order to the supplier is theirs.
import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from './auth'
import type { ReceivePrefill } from './sheets'
import { rupees } from './ui'

interface Row {
  sku: string
  name: string
  unit: string
  per_day: number
  available: number
  on_order: number
  days_left: number | null
  supplier: string | null
  rate: string | null
  base: number
  quantity: number
  reason: string | null
}
interface Suggestions {
  lead_time_days: number
  cover_days: number
  ai: boolean
  ai_problem: string | null
  models?: string[]
  sources: { title: string; url: string }[]
  groups: { supplier: string; lines: Row[] }[]
}
interface PO {
  id: number
  supplier: string
  status: 'draft' | 'sent' | 'received' | 'cancelled'
  created_at: string
  lines: { sku: string; name: string; unit: string; quantity: number; rate: string | null }[]
  text: string
}
type Edit = { include: boolean; quantity: number }

const btnPrimary =
  'rounded-lg bg-ink px-4 py-2 font-semibold text-paper disabled:opacity-50 focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard'
const btnGhost = 'rounded-lg border-2 border-ink/15 px-3 py-1.5 font-semibold hover:border-ink disabled:opacity-50'
const STATUS: Record<PO['status'], string> = {
  draft: 'Approved, not sent yet',
  sent: 'Sent to supplier',
  received: 'Goods arrived',
  cancelled: 'Cancelled',
}

async function json<T>(r: Response, fallback: string): Promise<T> {
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof body.detail === 'string' ? body.detail : fallback)
  return body as T
}

export function ReorderPage({ onReceive }: { onReceive: (prefill: ReceivePrefill) => void }) {
  const [data, setData] = useState<Suggestions | null>(null)
  const [thinking, setThinking] = useState(false)
  const [edits, setEdits] = useState<Record<string, Edit>>({})
  const [orders, setOrders] = useState<PO[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  const loadOrders = useCallback(async () => {
    setOrders(await json<PO[]>(await apiFetch('/api/purchase-orders'), 'Could not load purchase orders.'))
  }, [])

  const load = useCallback(async () => {
    setProblem(null)
    try {
      // Our own numbers first (instant), then Gemini's look at festivals and prices.
      setData(await json<Suggestions>(await apiFetch('/api/reorder?ai=false'), 'Could not work out the reorder list.'))
      void loadOrders()
      setThinking(true)
      setData(await json<Suggestions>(await apiFetch('/api/reorder?ai=true'), 'Gemini could not check festivals right now.'))
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setThinking(false)
    }
  }, [loadOrders])

  useEffect(() => {
    void load()
  }, [load])

  // New numbers reset the edits, but keep what the person unticked or typed.
  useEffect(() => {
    if (!data) return
    setEdits((old) => {
      const next: Record<string, Edit> = {}
      for (const g of data.groups) for (const r of g.lines) next[r.sku] = old[r.sku]?.include === false ? old[r.sku] : { include: true, quantity: r.quantity }
      return next
    })
  }, [data])

  async function approve(supplier: string, lines: Row[]) {
    const chosen = lines.filter((r) => edits[r.sku]?.include && (edits[r.sku]?.quantity ?? 0) > 0)
    if (!chosen.length) return
    setBusy(supplier)
    setProblem(null)
    try {
      const po = await json<PO>(
        await apiFetch('/api/purchase-orders', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            supplier,
            lines: chosen.map((r) => ({ sku: r.sku, quantity: edits[r.sku].quantity, rate: r.rate, reason: r.reason })),
          }),
        }),
        'Could not save the purchase order.',
      )
      setNote(`Purchase order #${po.id} for ${supplier} is ready to send.`)
      const r = await apiFetch('/api/reorder?ai=false')
      if (r.ok) setData(await r.json())
      await loadOrders()
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function setStatus(po: PO, status: 'sent' | 'received' | 'cancelled') {
    setBusy(`po-${po.id}`)
    try {
      await json(
        await apiFetch(`/api/purchase-orders/${po.id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status }),
        }),
        'Could not update the order.',
      )
      await loadOrders()
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function share(po: PO) {
    const canShare = typeof navigator.share === 'function'
    try {
      if (canShare) await navigator.share({ title: `Purchase order #${po.id}`, text: po.text })
      else await navigator.clipboard.writeText(po.text)
      setNote(canShare ? null : `Order #${po.id} copied. Paste it to ${po.supplier}.`)
      if (po.status === 'draft') await setStatus(po, 'sent')
    } catch {
      /* the person closed the share sheet */
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <header>
        <h2 className="text-2xl font-semibold">What to order</h2>
        {data && (
          <p className="mt-1 max-w-3xl text-[17px] text-ink-soft">
            Enough for the next {data.lead_time_days + data.cover_days} days: suppliers take about {data.lead_time_days} days,
            plus two weeks of sales at the last 4 weeks' rate.{' '}
            {thinking ? 'Gemini is checking festivals and prices…' : data.ai ? `Gemini checked upcoming festivals and prices${data.models?.length ? ` (planned by ${data.models.join(', ')})` : ''}.` : (data.ai_problem ?? '')}
          </p>
        )}
      </header>

      {note && <p className="rounded-xl bg-go/10 px-4 py-3 text-[17px] font-semibold text-go">{note}</p>}
      {problem && <p className="rounded-xl bg-hold/10 px-4 py-3 text-[16px] text-hold">{problem}</p>}
      {!data && !problem && <p className="text-[17px] text-ink-soft">Working it out…</p>}
      {data && data.groups.length === 0 && (
        <p className="text-[17px] text-ink-soft">Nothing needs ordering: every item that sells has enough stock for the next few weeks.</p>
      )}

      {data?.groups.map((g) => {
        const total = g.lines.reduce((t, r) => t + (edits[r.sku]?.include ? (edits[r.sku]?.quantity ?? 0) * Number(r.rate ?? 0) : 0), 0)
        const count = g.lines.filter((r) => edits[r.sku]?.include && edits[r.sku]?.quantity > 0).length
        return (
          <section key={g.supplier} className="rounded-2xl bg-paper p-4 shadow-[0_1px_0_rgb(28_36_51/0.15)]">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-3">
              <h3 className="text-xl font-semibold">{g.supplier}</h3>
              <button className={btnPrimary} disabled={!count || busy !== null || g.supplier === 'No supplier yet'} onClick={() => void approve(g.supplier, g.lines)}>
                {busy === g.supplier ? 'Saving…' : `Approve order${total ? ` (${rupees(total)})` : ''}`}
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-left">
                <thead className="text-[14px] text-ink-soft">
                  <tr>
                    <th className="w-10 pb-1 font-semibold">Buy</th>
                    <th className="pb-1 font-semibold">Item</th>
                    <th className="w-28 pr-4 pb-1 text-right font-semibold">Lasts</th>
                    <th className="w-28 pb-1 font-semibold">Order</th>
                    <th className="pb-1 pl-3 font-semibold">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {g.lines.map((r) => {
                    const e = edits[r.sku] ?? { include: true, quantity: r.quantity }
                    const changed = r.quantity !== r.base
                    return (
                      <tr key={r.sku} className={`border-t border-ink/10 align-top ${e.include ? '' : 'opacity-50'}`}>
                        <td className="py-2">
                          <input
                            type="checkbox"
                            className="size-5"
                            checked={e.include}
                            onChange={(ev) => setEdits((all) => ({ ...all, [r.sku]: { ...e, include: ev.target.checked } }))}
                            aria-label={`Buy ${r.name}`}
                          />
                        </td>
                        <td className="py-2">
                          <span className="block text-[17px] font-semibold">{r.name}</span>
                          <span className="text-[14px] text-ink-soft">
                            Sells {r.per_day}/day · {r.available} in stock{r.on_order ? ` · ${r.on_order} on order` : ''}
                            {r.rate ? ` · last ${rupees(r.rate)}/${r.unit}` : ''}
                          </span>
                        </td>
                        <td className={`py-2 pr-4 text-right text-[17px] tabular-nums ${r.days_left !== null && r.days_left < 5 ? 'font-semibold text-hold' : ''}`}>
                          {r.days_left === null ? '—' : `${Math.floor(r.days_left)} days`}
                        </td>
                        <td className="py-2">
                          <input
                            className="w-20 rounded-md border-2 border-ink/15 bg-paper px-2 py-1 text-[17px] tabular-nums outline-none focus:border-ink"
                            inputMode="numeric"
                            value={e.quantity}
                            onChange={(ev) => setEdits((all) => ({ ...all, [r.sku]: { ...e, quantity: Math.max(0, Number(ev.target.value) || 0) } }))}
                            aria-label={`How many ${r.unit} of ${r.name}`}
                          />
                          <span className="ml-1 text-[14px] text-ink-soft">{r.unit}</span>
                          {changed && <span className="block text-[13px] text-ink-soft">sales alone: {r.base}</span>}
                        </td>
                        <td className="py-2 pl-3 text-[15px]">
                          {changed && <span className="mr-1.5 rounded bg-stamp/15 px-1.5 py-0.5 text-[13px] font-semibold text-stamp">Gemini</span>}
                          {r.reason}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )
      })}

      {data && data.sources.length > 0 && (
        <p className="text-[14px] text-ink-soft">
          Gemini looked at:{' '}
          {data.sources.map((s, i) => (
            <span key={s.url}>
              {i > 0 && ', '}
              <a href={s.url} target="_blank" rel="noreferrer" className="underline">
                {s.title}
              </a>
            </span>
          ))}
        </p>
      )}

      <section>
        <h2 className="mb-3 text-xl font-semibold">Purchase orders</h2>
        {orders.length === 0 && <p className="text-[17px] text-ink-soft">None yet. Approve an order above and it shows here, ready to send.</p>}
        <ul className="flex flex-col gap-3">
          {orders.map((po) => (
            <li key={po.id} className="rounded-2xl bg-paper p-4 shadow-[0_1px_0_rgb(28_36_51/0.15)]">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-[17px]">
                  <b>#{po.id}</b> {po.supplier} <span className="text-ink-soft">· {STATUS[po.status]}</span>
                </p>
                <div className="flex flex-wrap gap-2">
                  {(po.status === 'draft' || po.status === 'sent') && (
                    <>
                      <button className={btnGhost} disabled={busy !== null} onClick={() => void share(po)}>
                        {po.status === 'draft' ? 'Send to supplier' : 'Send again'}
                      </button>
                      <button
                        className={btnGhost}
                        disabled={busy !== null}
                        onClick={() => {
                          onReceive({
                            supplier: po.supplier,
                            ref: `PO-${po.id}`,
                            lines: po.lines.map((l) => ({ sku: l.sku, quantity: l.quantity, rate: l.rate ? Number(l.rate) : null })),
                          })
                          void setStatus(po, 'received')
                        }}
                      >
                        Goods arrived
                      </button>
                      <button className="px-2 text-[15px] font-semibold text-ink-soft underline" disabled={busy !== null} onClick={() => void setStatus(po, 'cancelled')}>
                        Cancel
                      </button>
                    </>
                  )}
                </div>
              </div>
              <p className="mt-1 text-[15px] text-ink-soft">
                {po.lines.map((l) => `${l.quantity} ${l.unit} ${l.name}`).join(', ')}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
