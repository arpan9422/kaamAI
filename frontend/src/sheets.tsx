import { withToken } from './auth'
// Forms that do the same jobs as voice. Each one drafts, shows the read-back,
// and saves only when Confirm is tapped — exactly like saying "haan".
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { getJSON, postJSON, uploadBill, type Screen, type ToolResult } from './screen'
import { rupees, Stamp } from './ui'

/* ---------------------------------------------------------------- shell */

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    ref.current?.querySelector<HTMLElement>('input, select, button')?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 sm:items-center" onClick={onClose}>
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[92dvh] w-full max-w-lg overflow-y-auto rounded-t-2xl bg-paper shadow-2xl sm:rounded-2xl"
      >
        <div className="perforated h-2.5" aria-hidden />
        <div className="flex items-center justify-between gap-3 px-5 pt-2 pb-1 sm:px-6">
          <h2 className="text-xl font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded-full p-2 text-ink-soft hover:bg-floor" aria-label="Close">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden>
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
        <div className="px-5 pb-6 sm:px-6">{children}</div>
      </div>
    </div>
  )
}

type Step = { kind: 'form' } | { kind: 'review'; result: ToolResult } | { kind: 'done'; result: ToolResult }

/** Form -> read-back -> Confirm/Cancel -> stamp. */
function ActionSheet(props: {
  title: string
  screen: Screen
  submitLabel: string
  onClose: () => void
  onSubmit: () => Promise<ToolResult> | null
  children: ReactNode
}) {
  const { title, screen, submitLabel, onClose, onSubmit, children } = props
  const [step, setStep] = useState<Step>({ kind: 'form' })
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  async function guard(fn: () => Promise<void>) {
    setBusy(true)
    setProblem(null)
    try {
      await fn()
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const pending = onSubmit()
    if (!pending) return
    void guard(async () => {
      const r = await pending
      if (r.status === 'needs_confirmation') setStep({ kind: 'review', result: r })
      else setProblem(String(r.error ?? r.question ?? 'That did not work.'))
    })
  }

  const draftId = (r: ToolResult) => (r.batch ? undefined : Number(r.pending_action_id))

  const confirm = () =>
    guard(async () => {
      const r = await screen.confirm(draftId((step as { result: ToolResult }).result))
      if (r.ok) {
        setStep({ kind: 'done', result: r })
        window.setTimeout(onClose, 1800)
      } else setProblem(String(r.error ?? 'Not saved.'))
    })

  const cancel = () =>
    guard(async () => {
      await screen.cancel(draftId((step as { result: ToolResult }).result))
      setStep({ kind: 'form' })
    })

  const close = () => {
    if (step.kind === 'review') void screen.cancel(draftId(step.result)).catch(() => undefined)
    onClose()
  }

  return (
    <Sheet title={title} onClose={close}>
      {step.kind === 'form' && (
        <form onSubmit={submit} className="flex flex-col gap-4 pt-2">
          {children}
          {problem && <p className="border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">{problem}</p>}
          <button disabled={busy} className="mt-1 rounded-lg bg-ink py-3 text-[17px] font-semibold text-paper disabled:opacity-50">
            {busy ? 'Checking…' : submitLabel}
          </button>
        </form>
      )}

      {step.kind === 'review' && (
        <div className="pt-2">
          <p className="text-[15px] text-ink-soft">Check this. Nothing is saved yet.</p>
          {Array.isArray(step.result.batch) ? (
            <ul className="mt-2 flex flex-col gap-2">
              {(step.result.batch as string[]).map((line, i) => (
                <li key={i} className="flex gap-3 text-[18px] leading-snug font-medium">
                  <span className="mt-[9px] size-2 shrink-0 rounded-full bg-ink/40" aria-hidden />
                  {line}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[21px] leading-snug font-medium">{String(step.result.read_back)}</p>
          )}
          {Boolean(step.result.needs_manager_approval) && (
            <p className="mt-3 text-[15px]">
              <b>Goes to the manager after you confirm:</b> {String(step.result.needs_manager_approval)}
            </p>
          )}
          {problem && <p className="mt-3 border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">{problem}</p>}
          <div className="mt-5 flex gap-3">
            <button disabled={busy} onClick={() => void confirm()} className="flex-1 rounded-lg bg-go py-3 text-[17px] font-semibold text-paper disabled:opacity-50">
              Confirm
            </button>
            <button disabled={busy} onClick={() => void cancel()} className="rounded-lg border-2 border-hold px-5 text-[17px] font-semibold text-hold disabled:opacity-50">
              Cancel
            </button>
          </div>
        </div>
      )}

      {step.kind === 'done' && (
        <div className="relative min-h-36 pt-2">
          <p className="pr-36 text-[19px] leading-snug">
            {String(step.result.message ?? (step.result.status === 'sent_for_approval' ? 'Sent to the manager.' : 'Saved.'))}
          </p>
          <span className="absolute right-0 bottom-0">
            <Stamp
              text={
                step.result.status === 'sent_for_approval'
                  ? 'SENT'
                  : step.result.shipment_status
                    ? String(step.result.shipment_status).toUpperCase().replace('CREATED', 'PACKED')
                    : step.result.undone_id
                      ? 'REVERSED'
                      : step.result.purchase_id || Array.isArray(step.result.results)
                        ? 'IN STOCK'
                        : 'DONE'
              }
              tone="stamp"
            />
          </span>
        </div>
      )}
    </Sheet>
  )
}

/* ---------------------------------------------------------------- fields */

const boxCls = 'rounded-lg border-2 border-ink/15 bg-paper px-3 py-2.5 text-[17px] outline-none focus:border-ink'
const inputCls = `w-full ${boxCls}`

function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-[15px] font-semibold">
        {label}
      </label>
      {children(id)}
      {hint && <span className="text-sm text-ink-soft">{hint}</span>}
    </div>
  )
}

function Choice<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-semibold">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([v, text]) => (
          <button
            type="button"
            key={v}
            aria-pressed={value === v}
            onClick={() => onChange(v)}
            className={`rounded-full border-2 px-4 py-1.5 text-[16px] font-medium ${value === v ? 'border-ink bg-ink text-paper' : 'border-ink/15'}`}
          >
            {text}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

/* ---------------------------------------------------------------- dispatch an order */

interface OrderLine {
  sku: string
  name: string
  unit: string
  quantity: number
  remaining: number
}
interface Order {
  order_ref: string
  customer: string
  destination: string
  status: string
  lines: OrderLine[]
}

export function DispatchSheet({ screen, onClose }: { screen: Screen; onClose: () => void }) {
  const [orders, setOrders] = useState<Order[]>([])
  const [ref, setRef] = useState('')
  const [qty, setQty] = useState<Record<string, number>>({})
  const [mode, setMode] = useState<'now' | 'pack'>('now')

  useEffect(() => {
    getJSON<Order[]>('/api/orders?open_only=true').then((list) => {
      setOrders(list)
      if (list[0]) pick(list[0])
    })
  }, [])

  function pick(o: Order) {
    setRef(o.order_ref)
    setQty(Object.fromEntries(o.lines.map((l) => [l.sku, l.remaining])))
  }
  const order = orders.find((o) => o.order_ref === ref)

  return (
    <ActionSheet
      title="Dispatch an order"
      screen={screen}
      submitLabel="Check and read back"
      onClose={onClose}
      onSubmit={() =>
        order
          ? screen.run('create_shipment', {
              order_ref: order.order_ref,
              dispatch_now: mode === 'now',
              items: order.lines.filter((l) => (qty[l.sku] ?? 0) > 0).map((l) => ({ product: l.sku, quantity: qty[l.sku] })),
            })
          : null
      }
    >
      <Field label="Order">
        {(id) => (
          <select id={id} className={inputCls} value={ref} onChange={(e) => pick(orders.find((o) => o.order_ref === e.target.value)!)}>
            {orders.map((o) => (
              <option key={o.order_ref} value={o.order_ref}>
                {o.order_ref}: {o.customer}, {o.destination}
              </option>
            ))}
          </select>
        )}
      </Field>
      {order && (
        <div className="flex flex-col gap-2">
          <span className="text-[15px] font-semibold">How many to send</span>
          {order.lines.map((l) => (
            <label key={l.sku} className="flex items-center gap-3">
              <span className="min-w-0 flex-1 text-[16px] leading-snug">
                {l.name}
                <span className="block text-sm text-ink-soft">
                  {l.remaining} of {l.quantity} {l.unit} left to send
                </span>
              </span>
              <input
                type="number"
                inputMode="numeric"
                min={0}
                max={l.remaining}
                className={`${boxCls} w-24 shrink-0 text-right tabular-nums`}
                value={qty[l.sku] ?? 0}
                onChange={(e) => setQty((q) => ({ ...q, [l.sku]: Math.max(0, Number(e.target.value)) }))}
              />
            </label>
          ))}
        </div>
      )}
      <Choice label="When" value={mode} onChange={setMode} options={[['now', 'Dispatch now'], ['pack', 'Only pack']]} />
    </ActionSheet>
  )
}

/* ---------------------------------------------------------------- receive stock (purchase) */

interface StockRow {
  sku: string
  name: string
  unit: string
  available: number
}
interface LastBuy {
  sku: string
  unit_cost: string
  supplier: string | null
  created_at: string
}
interface Line {
  key: number
  sku: string
  quantity: string
  rate: string
  readAs?: string // the name as written on the bill
}
interface ScannedBill {
  attachment_id: number
  supplier: string | null
  supplier_known: boolean
  bill_no: string | null
  total: number | null
  items: { name: string; quantity: number | null; rate: number | null; match: { sku: string } | null; candidates: { sku: string }[] }[]
}

let lineKey = 0
const newLine = (sku = '', quantity = '', rate = '', readAs?: string): Line => ({ key: ++lineKey, sku, quantity, rate, readAs })

function daysAgo(iso: string): string {
  const d = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000)
  return d <= 0 ? 'today' : d === 1 ? 'yesterday' : `${d} days ago`
}

/** "+7% costlier" / "4% cheaper" against the last purchase. */
function PriceBadge({ rate, last }: { rate: number; last?: LastBuy }) {
  if (!last || !rate) return null
  const prev = Number(last.unit_cost)
  const pct = ((rate - prev) / prev) * 100
  if (Math.abs(pct) < 0.5) return <span className="rounded-full bg-ink/10 px-2 py-0.5 text-[13px] font-semibold">same rate</span>
  const up = pct > 0
  return (
    <span className={`rounded-full px-2 py-0.5 text-[13px] font-semibold ${up ? 'bg-hold/15 text-hold' : 'bg-go/15 text-go'}`}>
      {up ? '+' : '−'}
      {Math.abs(pct).toFixed(0)}% {up ? 'costlier' : 'cheaper'}
    </span>
  )
}

export interface ReceivePrefill {
  supplier: string
  ref?: string
  lines: { sku: string; quantity: number; rate: number | null }[]
}

export function ReceiveSheet(props: { screen: Screen; onClose: () => void; sku?: string; employeeId: number | null; prefill?: ReceivePrefill }) {
  const { screen, onClose, sku, employeeId, prefill } = props
  const [rows, setRows] = useState<StockRow[]>([])
  const [lastBuy, setLastBuy] = useState<Record<string, LastBuy>>({})
  const [suppliers, setSuppliers] = useState<string[]>([])
  const [lines, setLines] = useState<Line[]>(() =>
    prefill?.lines.length
      ? prefill.lines.map((l) => newLine(l.sku, String(l.quantity), l.rate != null ? String(l.rate) : ''))
      : [newLine(sku)],
  )
  const [supplier, setSupplier] = useState(prefill?.supplier ?? '')
  const [billRef, setBillRef] = useState(prefill?.ref ?? '')
  const [bill, setBill] = useState<{ id: number; url: string; preview: string } | null>(null)
  const [billBusy, setBillBusy] = useState<'upload' | 'read' | null>(null)
  const [billNote, setBillNote] = useState<string | null>(null)
  const supplierList = useId()

  useEffect(() => {
    getJSON<StockRow[]>('/api/inventory').then((list) => {
      const sorted = [...list].sort((a, b) => a.name.localeCompare(b.name))
      setRows(sorted)
      setLines((ls) => ls.map((l) => (l.sku ? l : { ...l, sku: sorted[0]?.sku ?? '' })))
    })
    getJSON<LastBuy[]>('/api/purchases?limit=300').then((list) => {
      const latest: Record<string, LastBuy> = {}
      for (const p of list) latest[p.sku] ??= p // newest first
      setLastBuy(latest)
    })
    getJSON<{ supplier: string }[]>('/api/payables').then((list) => setSuppliers(list.map((s) => s.supplier)))
  }, [])

  // Picking a product with no rate yet: suggest the last purchase's supplier.
  const firstSku = lines[0]?.sku
  useEffect(() => {
    const last = firstSku ? lastBuy[firstSku] : undefined
    if (last?.supplier) setSupplier((s) => s || last.supplier || '')
  }, [firstSku, lastBuy])

  const update = (key: number, patch: Partial<Line>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)))
  const total = lines.reduce((sum, l) => sum + Number(l.quantity || 0) * Number(l.rate || 0), 0)

  async function pickPhoto(file: File | undefined) {
    if (!file) return
    setBillNote(null)
    setBillBusy('upload')
    try {
      const up = await uploadBill(file, employeeId)
      setBill({ ...up, preview: URL.createObjectURL(file) })
    } catch (e) {
      setBillNote((e as Error).message)
    } finally {
      setBillBusy(null)
    }
  }

  async function readBill() {
    if (!bill) return
    setBillNote(null)
    setBillBusy('read')
    try {
      const r = await postJSON<ScannedBill>('/api/bills/scan', { attachment_id: bill.id })
      if (r.supplier) setSupplier(r.supplier)
      if (r.bill_no) setBillRef(r.bill_no)
      const read = r.items.map((it) =>
        newLine(it.match?.sku ?? it.candidates[0]?.sku ?? '', it.quantity ? String(it.quantity) : '', it.rate ? String(it.rate) : '', it.name),
      )
      if (read.length) setLines(read)
      const unsure = r.items.filter((it) => !it.match).length
      setBillNote(
        `Read ${r.items.length} item${r.items.length === 1 ? '' : 's'} from the bill${r.total ? `, total ${rupees(r.total)}` : ''}.` +
          (unsure ? ` Check the product on ${unsure} line${unsure === 1 ? '' : 's'} marked “check”.` : ' Check the numbers, then continue.') +
          (r.supplier && !r.supplier_known ? ` “${r.supplier}” is a new supplier.` : ''),
      )
    } catch (e) {
      setBillNote((e as Error).message)
    } finally {
      setBillBusy(null)
    }
  }

  async function submit(): Promise<ToolResult> {
    const ready = lines.filter((l) => l.sku && Number(l.quantity) > 0)
    if (!ready.length) throw new Error('Add at least one item with a quantity.')
    if (ready.some((l) => !(Number(l.rate) > 0))) throw new Error('Enter the purchase rate for every item.')
    let last: ToolResult = {}
    for (const [i, l] of ready.entries()) {
      last = await screen.run(
        'receive_stock',
        {
          product: l.sku,
          quantity: Number(l.quantity),
          unit_cost: Number(l.rate),
          supplier: supplier || null,
          bill_ref: billRef || null,
          attachment_id: bill?.id ?? null,
        },
        i === 0, // later lines join the first one's batch
      )
      if (last.status !== 'needs_confirmation') {
        if (i > 0) await screen.cancel()
        return last
      }
    }
    return last
  }

  return (
    <ActionSheet title="Stock aaya: add a purchase" screen={screen} submitLabel="Check and read back" onClose={onClose} onSubmit={() => submit()}>
      {/* Bill photo first: one photo can fill the whole form. */}
      <div className="rounded-lg border-2 border-dashed border-ink/20 p-3">
        {bill ? (
          <div className="flex items-center gap-3">
            <a href={withToken(bill.url)} target="_blank" rel="noreferrer" className="shrink-0">
              <img src={bill.preview} alt="Bill photo" className="h-16 w-14 rounded object-cover" />
            </a>
            <div className="min-w-0 flex-1 text-[15px]">
              <p className="font-semibold">Bill photo attached</p>
              <label className="cursor-pointer text-ink-soft underline">
                Change photo
                <input type="file" accept="image/*,application/pdf" capture="environment" className="sr-only" onChange={(e) => void pickPhoto(e.target.files?.[0])} />
              </label>
            </div>
            <button
              type="button"
              disabled={billBusy !== null}
              onClick={() => void readBill()}
              className="shrink-0 rounded-lg bg-stamp px-3 py-2 text-[15px] font-semibold text-paper disabled:opacity-50"
            >
              {billBusy === 'read' ? 'Reading…' : 'Read the bill'}
            </button>
          </div>
        ) : (
          <label className="flex cursor-pointer items-center justify-between gap-3">
            <span>
              <span className="block text-[16px] font-semibold">Photo of the bill</span>
              <span className="text-sm text-ink-soft">Optional. KaamAI can read it and fill this form.</span>
            </span>
            <span className="shrink-0 rounded-lg border-2 border-ink/20 px-3 py-2 text-[15px] font-semibold">
              {billBusy === 'upload' ? 'Uploading…' : 'Take photo'}
            </span>
            <input type="file" accept="image/*,application/pdf" capture="environment" className="sr-only" onChange={(e) => void pickPhoto(e.target.files?.[0])} />
          </label>
        )}
        {billNote && <p className="mt-2 text-[14px] text-ink-soft">{billNote}</p>}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Field label="Supplier">
          {(id) => (
            <>
              <input id={id} list={supplierList} className={inputCls} value={supplier} onChange={(e) => setSupplier(e.target.value)} />
              <datalist id={supplierList}>
                {suppliers.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </>
          )}
        </Field>
        <Field label="Bill no.">{(id) => <input id={id} className={inputCls} value={billRef} onChange={(e) => setBillRef(e.target.value)} />}</Field>
      </div>

      <div className="flex flex-col gap-3">
        {lines.map((l, i) => {
          const row = rows.find((r) => r.sku === l.sku)
          const last = lastBuy[l.sku]
          const unsure = l.readAs && row && !row.name.toLowerCase().includes(l.readAs.split(' ')[0]?.toLowerCase() ?? '')
          return (
            <div key={l.key} className="rounded-lg bg-floor/60 p-3">
              <div className="flex items-center gap-2">
                <label className="sr-only" htmlFor={`p-${l.key}`}>
                  Product {i + 1}
                </label>
                <select id={`p-${l.key}`} className={`${boxCls} min-w-0 flex-1`} value={l.sku} onChange={(e) => update(l.key, { sku: e.target.value })}>
                  {rows.map((r) => (
                    <option key={r.sku} value={r.sku}>
                      {r.name}
                    </option>
                  ))}
                </select>
                {lines.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}
                    className="shrink-0 rounded-full p-2 text-ink-soft hover:bg-paper"
                    aria-label={`Remove item ${i + 1}`}
                  >
                    <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden>
                      <path d="M6 6l12 12M18 6L6 18" />
                    </svg>
                  </button>
                )}
              </div>
              {l.readAs && (
                <p className="mt-1 text-[13px] text-ink-soft">
                  On the bill: “{l.readAs}”{unsure && <b className="ml-1 text-hold">check</b>}
                </p>
              )}
              <div className="mt-2 grid grid-cols-2 gap-2">
                <label className="flex flex-col gap-1 text-[14px] font-semibold">
                  Quantity{row ? ` (${row.unit})` : ''}
                  <input type="number" inputMode="numeric" min={1} className={`${boxCls} tabular-nums`} value={l.quantity} onChange={(e) => update(l.key, { quantity: e.target.value })} />
                </label>
                <label className="flex flex-col gap-1 text-[14px] font-semibold">
                  Rate per {row?.unit ?? 'unit'} (Rs)
                  <input type="number" inputMode="decimal" min={0} step="0.01" className={`${boxCls} tabular-nums`} value={l.rate} onChange={(e) => update(l.key, { rate: e.target.value })} />
                </label>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[14px] text-ink-soft">
                {last ? (
                  <>
                    <span>
                      Last: {rupees(last.unit_cost)}
                      {last.supplier ? ` from ${last.supplier}` : ''}, {daysAgo(last.created_at)}
                    </span>
                    <PriceBadge rate={Number(l.rate)} last={last} />
                    {!l.rate && (
                      <button type="button" onClick={() => update(l.key, { rate: String(Number(last.unit_cost)) })} className="font-semibold text-ink underline">
                        Use last rate
                      </button>
                    )}
                  </>
                ) : (
                  <span>No earlier purchase of this item.</span>
                )}
                {Number(l.quantity) > 0 && Number(l.rate) > 0 && (
                  <span className="ml-auto font-semibold text-ink tabular-nums">{rupees(Number(l.quantity) * Number(l.rate))}</span>
                )}
              </div>
            </div>
          )
        })}
        <div className="flex items-center justify-between">
          <button type="button" onClick={() => setLines((ls) => [...ls, newLine(rows[0]?.sku ?? '')])} className="text-[15px] font-semibold underline">
            + Add another item
          </button>
          {total > 0 && <span className="text-[17px] font-semibold tabular-nums">Total {rupees(total)}</span>}
        </div>
      </div>
    </ActionSheet>
  )
}

/* ---------------------------------------------------------------- pay a supplier (managers) */

export function PaySupplierSheet({ screen, onClose, supplier: preset }: { screen: Screen; onClose: () => void; supplier?: string }) {
  const [list, setList] = useState<{ supplier: string; we_owe: string }[]>([])
  const [supplier, setSupplier] = useState(preset ?? '')
  const [amount, setAmount] = useState('')
  const [mode, setMode] = useState<'bank' | 'upi' | 'cheque' | 'cash'>('bank')

  useEffect(() => {
    getJSON<{ supplier: string; we_owe: string }[]>('/api/payables').then((l) => {
      setList(l)
      setSupplier((s) => s || l[0]?.supplier || '')
    })
  }, [])
  const owe = list.find((s) => s.supplier === supplier)?.we_owe

  return (
    <ActionSheet
      title="Pay a supplier"
      screen={screen}
      submitLabel="Check and read back"
      onClose={onClose}
      onSubmit={() => (Number(amount) > 0 ? screen.run('pay_supplier', { supplier, amount: Number(amount), mode }) : null)}
    >
      <Field label="Supplier" hint={owe ? `We owe ${rupees(owe)}` : undefined}>
        {(id) => (
          <select id={id} className={inputCls} value={supplier} onChange={(e) => setSupplier(e.target.value)}>
            {list.map((s) => (
              <option key={s.supplier} value={s.supplier}>
                {s.supplier}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Amount (Rs)">
        {(id) => <input id={id} type="number" inputMode="numeric" min={1} required className={`${inputCls} tabular-nums`} value={amount} onChange={(e) => setAmount(e.target.value)} />}
      </Field>
      <Choice label="Paid by" value={mode} onChange={setMode} options={[['bank', 'Bank'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash']]} />
    </ActionSheet>
  )
}

/* ---------------------------------------------------------------- payment received */

export function PaymentSheet({ screen, onClose }: { screen: Screen; onClose: () => void }) {
  const [parties, setParties] = useState<{ party: string; outstanding: string }[]>([])
  const [party, setParty] = useState('')
  const [amount, setAmount] = useState('')
  const [mode, setMode] = useState<'cash' | 'upi' | 'cheque' | 'bank'>('cash')
  const [reference, setReference] = useState('')

  useEffect(() => {
    getJSON<{ party: string; outstanding: string }[]>('/api/balances').then((list) => {
      setParties(list)
      setParty((p) => p || list[0]?.party || '')
    })
  }, [])
  const due = parties.find((p) => p.party === party)?.outstanding

  return (
    <ActionSheet
      title="Payment mila"
      screen={screen}
      submitLabel="Check and read back"
      onClose={onClose}
      onSubmit={() =>
        Number(amount) > 0 ? screen.run('record_payment', { party, amount: Number(amount), mode, reference: reference || null }) : null
      }
    >
      <Field label="From customer" hint={due ? `Owes ${rupees(due)}` : undefined}>
        {(id) => (
          <select id={id} className={inputCls} value={party} onChange={(e) => setParty(e.target.value)}>
            {parties.map((p) => (
              <option key={p.party} value={p.party}>
                {p.party}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Amount (Rs)">
        {(id) => <input id={id} type="number" inputMode="numeric" min={1} required className={`${inputCls} tabular-nums`} value={amount} onChange={(e) => setAmount(e.target.value)} />}
      </Field>
      <Choice label="Paid by" value={mode} onChange={setMode} options={[['cash', 'Cash'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['bank', 'Bank']]} />
      {mode !== 'cash' && (
        <Field label="Reference" hint="Optional: UPI or cheque number">
          {(id) => <input id={id} className={inputCls} value={reference} onChange={(e) => setReference(e.target.value)} />}
        </Field>
      )}
    </ActionSheet>
  )
}

/* ---------------------------------------------------------------- shipment status changes */

export function ShipmentActionSheet(props: {
  screen: Screen
  onClose: () => void
  shipmentId: number
  action: 'dispatch' | 'cancel' | 'delivered' | 'failed'
}) {
  const { screen, onClose, shipmentId, action } = props
  const [remarks, setRemarks] = useState('')
  const delivery = action === 'delivered' || action === 'failed'
  const title = {
    dispatch: `Dispatch shipment #${shipmentId}`,
    cancel: `Cancel shipment #${shipmentId}`,
    delivered: `Shipment #${shipmentId} delivered`,
    failed: `Shipment #${shipmentId} not delivered`,
  }[action]
  return (
    <ActionSheet
      title={title}
      screen={screen}
      submitLabel="Check and read back"
      onClose={onClose}
      onSubmit={() =>
        delivery
          ? screen.run('record_delivery', { shipment_id: shipmentId, outcome: action, remarks: remarks || null })
          : screen.run('update_dispatch_status', { shipment_id: shipmentId, status: action === 'dispatch' ? 'dispatched' : 'cancelled' })
      }
    >
      {delivery ? (
        <Field label={action === 'delivered' ? 'Who received it?' : 'What went wrong?'} hint="Optional">
          {(id) => <input id={id} className={inputCls} value={remarks} onChange={(e) => setRemarks(e.target.value)} />}
        </Field>
      ) : (
        <p className="text-[17px] text-ink-soft">
          {action === 'dispatch' ? 'Stock reserved for this shipment will leave the warehouse.' : 'Reserved stock goes back to available.'}
        </p>
      )}
    </ActionSheet>
  )
}

/* ---------------------------------------------------------------- undo (managers) */

export function UndoSheet({ screen, onClose, target }: { screen: Screen; onClose: () => void; target: { id: number; summary: string } }) {
  const [reason, setReason] = useState('')
  return (
    <ActionSheet
      title="Undo a saved action"
      screen={screen}
      submitLabel="Check what will be reversed"
      onClose={onClose}
      onSubmit={() => screen.run('undo_transaction', { pending_action_id: target.id, reason: reason || null })}
    >
      <p className="text-[17px] leading-snug">{target.summary}</p>
      <Field label="Why?" hint="Optional, kept in the log">
        {(id) => <input id={id} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Wrong quantity, wrong customer…" />}
      </Field>
    </ActionSheet>
  )
}
