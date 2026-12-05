// Store settings: details, the join code and its printable QR poster, store-wide limits.
import QRCode from 'qrcode'
import { useEffect, useState, type FormEvent } from 'react'
import { apiFetch, useAuth } from './auth'

interface StoreInfo {
  id: number
  name: string
  city: string | null
  address: string | null
  phone: string | null
  gstin: string | null
  code?: string
  settings?: { approval_limits?: Record<string, number> }
  defaults?: { approval_limits: Record<string, number> }
}

const LIMIT_LABELS: Record<string, string> = {
  dispatch_value: 'Dispatch value',
  payment_amount: 'Payment received',
  expense_amount: 'Expense',
  receive_value: 'Stock received (at cost)',
  supplier_payment: 'Supplier payment',
}
const input = 'w-full rounded-md border-2 border-ink/15 bg-paper px-3 py-2 text-[16px] outline-none focus:border-ink'
const btnPrimary = 'rounded-lg bg-ink px-5 py-2.5 font-semibold text-paper disabled:opacity-50 focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard'
const btnGhost = 'rounded-lg border-2 border-ink/15 px-4 py-2 font-semibold hover:border-ink disabled:opacity-50'

async function send(url: string, method: string, body?: unknown) {
  const r = await apiFetch(url, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That did not go through. Try again.')
  return data
}

export function StorePage() {
  const { can, refresh } = useAuth()
  const [info, setInfo] = useState<StoreInfo | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    apiFetch('/api/store').then((r) => r.json()).then(setInfo)
  }, [tick])
  if (!info) return null
  const reload = () => {
    setTick((t) => t + 1)
    void refresh()
  }

  return (
    <div className="mt-2 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      {info.code && <JoinCode info={info} canChange={can('manage_store')} onChange={reload} />}
      {can('manage_store') && (
        <div className="flex flex-col gap-10">
          <Details info={info} onSaved={reload} />
          <StoreLimits info={info} onSaved={reload} />
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- code, QR, poster

function JoinCode({ info, canChange, onChange }: { info: StoreInfo; canChange: boolean; onChange: () => void }) {
  const link = `${location.origin}/join/${info.code}`
  const [qr, setQr] = useState('')
  const [confirm, setConfirm] = useState(false)
  useEffect(() => {
    QRCode.toString(link, { type: 'svg', margin: 1, errorCorrectionLevel: 'M', color: { dark: '#1c2433', light: '#00000000' } }).then(setQr)
  }, [link])

  return (
    <section aria-label="Join code and poster" className="flex flex-col gap-4">
      <div>
        <h2 className="text-xl font-semibold">Join code and poster</h2>
        <p className="mt-1 text-[15px] text-ink-soft">
          Print the poster and put it up at the dock. People scan it, sign in, and ask to join; you let them in on the Team page.
        </p>
      </div>

      {/* The poster as it prints (A4); on screen it's a preview. */}
      <div translate="no" className="print-poster always-light mx-auto w-full max-w-[420px] overflow-hidden rounded-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]">
        <div className="hazard-tape h-4" aria-hidden />
        <div className="flex flex-col items-center px-8 pt-6 pb-8 text-center">
          <p className="font-stencil text-[22px] tracking-wide text-ink-soft">KaamAI</p>
          <p className="poster-store mt-1 text-[30px] leading-tight font-bold">{info.name}</p>
          {info.city && <p className="text-[17px] text-ink-soft">{info.city}</p>}
          <div className="poster-qr mt-5 w-[62%]" role="img" aria-label={`QR code for ${link}`} dangerouslySetInnerHTML={{ __html: qr }} />
          <p className="mt-5 text-[22px] font-semibold">Scan to join</p>
          <p className="text-[20px] leading-snug">स्कैन करें और जुड़ें</p>
          <p className="text-[20px] leading-snug">स्कॅन करा आणि सामील व्हा</p>
          <div className="mt-5 w-full border-t-2 border-dashed border-ink/20 pt-4">
            <p className="text-[15px] text-ink-soft">or type this store code in KaamAI</p>
            <p className="poster-code font-stencil text-[56px] leading-none tracking-[0.12em]">{info.code}</p>
          </div>
        </div>
        <div className="hazard-tape h-4" aria-hidden />
      </div>

      <div className="flex flex-wrap gap-2">
        <button className={btnPrimary} onClick={() => window.print()}>Print poster</button>
        <button className={btnGhost} onClick={() => void navigator.clipboard.writeText(link)}>Copy join link</button>
        {canChange && !confirm && (
          <button className={`${btnGhost} text-hold`} onClick={() => setConfirm(true)}>Make a new code</button>
        )}
      </div>
      {confirm && (
        <div role="alertdialog" aria-label="Make a new code" className="flex flex-wrap items-center gap-3 border-l-4 border-hold bg-paper px-4 py-3">
          <p className="flex-1 text-[15px]">
            The old code and printed posters stop working. People already in the store aren't affected. Do this if the code got out.
          </p>
          <button className={btnGhost} onClick={() => setConfirm(false)}>Keep this code</button>
          <button
            className="rounded-lg bg-hold px-4 py-2 font-semibold text-paper"
            onClick={() => void send('/api/store/code', 'POST').then(() => (setConfirm(false), onChange()))}
          >
            Make a new code
          </button>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- details

function Details({ info, onSaved }: { info: StoreInfo; onSaved: () => void }) {
  const [form, setForm] = useState({ name: info.name, city: info.city ?? '', address: info.address ?? '', phone: info.phone ?? '', gstin: info.gstin ?? '' })
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | string>('idle')
  const field = (key: keyof typeof form, label: string, extra: Record<string, unknown> = {}) => (
    <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
      {label}
      <input className={input} value={form[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} {...extra} />
    </label>
  )
  return (
    <form
      aria-label="Store details"
      className="flex flex-col gap-4"
      onSubmit={async (e: FormEvent) => {
        e.preventDefault()
        setState('saving')
        try {
          await send('/api/store', 'PATCH', form)
          setState('saved')
          onSaved()
        } catch (err) {
          setState((err as Error).message)
        }
      }}
    >
      <h2 className="text-xl font-semibold">Store details</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        {field('name', 'Name', { required: true, minLength: 2 })}
        {field('city', 'City')}
      </div>
      {field('address', 'Address', { autoComplete: 'street-address' })}
      <div className="grid gap-4 sm:grid-cols-2">
        {field('phone', 'Phone', { inputMode: 'tel' })}
        {field('gstin', 'GSTIN', { maxLength: 20, className: `${input} uppercase` })}
      </div>
      <div className="flex items-center gap-3">
        <button disabled={state === 'saving'} className={btnPrimary}>Save details</button>
        {state === 'saved' && <span role="status" className="text-[15px] text-go">Saved</span>}
        {!['idle', 'saving', 'saved'].includes(state) && <span role="alert" className="text-[15px] text-hold">{state}</span>}
      </div>
    </form>
  )
}

function StoreLimits({ info, onSaved }: { info: StoreInfo; onSaved: () => void }) {
  const defaults = info.defaults?.approval_limits ?? {}
  const [limits, setLimits] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(info.settings?.approval_limits ?? {}).map(([k, v]) => [k, String(v)])),
  )
  const [state, setState] = useState<'idle' | 'saved' | string>('idle')
  return (
    <form
      aria-label="Store-wide limits"
      className="flex flex-col gap-4"
      onSubmit={async (e: FormEvent) => {
        e.preventDefault()
        try {
          const body = Object.fromEntries(Object.keys(LIMIT_LABELS).map((k) => [k, limits[k] ? Number(limits[k]) : null]))
          await send('/api/store', 'PATCH', { approval_limits: body })
          setState('saved')
          onSaved()
        } catch (err) {
          setState((err as Error).message)
        }
      }}
    >
      <div>
        <h2 className="text-xl font-semibold">Limits for everyone</h2>
        <p className="mt-1 text-[15px] text-ink-soft">
          Above these, an action waits for approval. A position can set its own limits on the Team page; those win.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {Object.entries(LIMIT_LABELS).map(([key, label]) => (
          <label key={key} className="flex flex-col gap-1 text-[14px] font-semibold">
            {label}
            <span className="flex items-center rounded-md border-2 border-ink/15 bg-paper focus-within:border-ink">
              <span className="pl-3 text-ink-soft" aria-hidden>₹</span>
              <input
                className="w-full bg-transparent px-2 py-2 text-[16px] outline-none"
                inputMode="numeric"
                value={limits[key] ?? ''}
                placeholder={defaults[key] !== undefined ? Number(defaults[key]).toLocaleString('en-IN') : ''}
                onChange={(e) => setLimits((x) => ({ ...x, [key]: e.target.value.replace(/\D/g, '') }))}
              />
            </span>
          </label>
        ))}
      </div>
      <div className="flex items-center gap-3">
        <button className={btnPrimary}>Save limits</button>
        {state === 'saved' && <span role="status" className="text-[15px] text-go">Saved</span>}
        {!['idle', 'saved'].includes(state) && <span role="alert" className="text-[15px] text-hold">{state}</span>}
      </div>
    </form>
  )
}
