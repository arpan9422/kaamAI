// From paper: photograph the old stock register or khata, check what Gemini read, save.
// Nothing is saved until the person presses Save; every row can be changed or left out.
import { useState } from 'react'
import { apiFetch, withToken } from './auth'

type Kind = 'stock' | 'khata'

interface StockRead {
  read: string
  photo_url: string | null
  unsure: boolean
  quantity: number | null
  unit: string
  rate: number | null
  match: { sku: string; name: string; unit: string; stock_now: number } | null
  candidates: { sku: string; name: string }[]
  name: string
  aliases: string[]
}
interface KhataRead {
  read: string
  photo_url: string | null
  unsure: boolean
  party: string
  known: boolean
  candidates: string[]
  amount: number | null
  side: 'owes_us' | 'we_owe'
}
interface Scan {
  kind: Kind
  attachment_ids: number[]
  photos: string[]
  rows: (StockRead | KhataRead)[]
  problems?: string[]
}
interface StockRow extends StockRead {
  include: boolean
  sku: string
}
interface KhataRow extends KhataRead {
  include: boolean
}

const input = 'w-full rounded-md border-2 border-ink/15 bg-paper px-2 py-1.5 text-[16px] outline-none focus:border-ink'
const btnPrimary =
  'rounded-lg bg-ink px-5 py-2.5 font-semibold text-paper disabled:opacity-50 focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard'
const btnGhost = 'rounded-lg border-2 border-ink/15 px-4 py-2 font-semibold hover:border-ink disabled:opacity-50'

const KINDS: { kind: Kind; title: string; body: string }[] = [
  { kind: 'stock', title: 'Stock register', body: 'Items and how many you have. Sets the stock count for each item.' },
  { kind: 'khata', title: 'Khata', body: 'Who owes you and whom you owe. Adds their balance as it stands today.' },
]

async function detail(r: Response, fallback: string): Promise<string> {
  const body = await r.json().catch(() => ({}))
  return typeof body.detail === 'string' ? body.detail : fallback
}

export function ImportPage({ canStock, canKhata }: { canStock: boolean; canKhata: boolean }) {
  const [kind, setKind] = useState<Kind>(canStock ? 'stock' : 'khata')
  const [files, setFiles] = useState<File[]>([])
  const [reading, setReading] = useState(false)
  const [scan, setScan] = useState<Scan | null>(null)
  const [stock, setStock] = useState<StockRow[]>([])
  const [khata, setKhata] = useState<KhataRow[]>([])
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)

  function reset() {
    setFiles([])
    setScan(null)
    setStock([])
    setKhata([])
    setProblem(null)
  }

  async function read() {
    setReading(true)
    setProblem(null)
    setDone(null)
    const form = new FormData()
    form.append('kind', kind)
    files.forEach((f) => form.append('files', f))
    try {
      const r = await apiFetch('/api/import/scan', { method: 'POST', body: form })
      if (!r.ok) throw new Error(await detail(r, 'Could not read those pages. Try clearer photos.'))
      const s = (await r.json()) as Scan
      setScan(s)
      if (s.kind === 'stock') {
        setStock((s.rows as StockRead[]).map((x) => ({ ...x, include: x.quantity != null, sku: x.match?.sku ?? '' })))
      } else {
        setKhata((s.rows as KhataRead[]).map((x) => ({ ...x, include: !!x.amount })))
      }
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setReading(false)
    }
  }

  const chosen = scan?.kind === 'stock' ? stock.filter((r) => r.include) : khata.filter((r) => r.include)

  async function save() {
    if (!scan) return
    setSaving(true)
    setProblem(null)
    const body =
      scan.kind === 'stock'
        ? {
            kind: 'stock',
            attachment_ids: scan.attachment_ids,
            stock: stock
              .filter((r) => r.include)
              .map((r) => ({
                sku: r.sku || null,
                name: r.sku ? (r.match?.name ?? r.name) : r.name,
                unit: r.unit,
                quantity: Math.round(r.quantity ?? 0),
                rate: r.rate,
                aliases: r.sku ? [] : r.aliases,
              })),
          }
        : {
            kind: 'khata',
            attachment_ids: scan.attachment_ids,
            khata: khata.filter((r) => r.include).map((r) => ({ party: r.party, amount: r.amount, side: r.side })),
          }
    try {
      const r = await apiFetch('/api/import/commit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (!r.ok) throw new Error(await detail(r, 'Not saved. Check the rows and try again.'))
      const s = await r.json()
      setDone(
        s.kind === 'stock'
          ? `Saved. ${s.products_updated} stock counts updated, ${s.products_created} new items added.`
          : `Saved. ${s.balances} opening balances added to Money.`,
      )
      reset()
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h2 className="text-2xl font-semibold">Bring in your paper register</h2>
        <p className="mt-1 max-w-2xl text-[17px] text-ink-soft">
          Take photos of the pages. Handwriting in Hindi, Marathi or English is fine. You check every row before anything is saved.
        </p>
      </header>

      {done && <p className="rounded-xl bg-go/10 px-4 py-3 text-[17px] font-semibold text-go">{done}</p>}

      {!scan && (
        <>
          <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="What is in the photos">
            {KINDS.filter((k) => (k.kind === 'stock' ? canStock : canKhata)).map((k) => (
              <button
                key={k.kind}
                role="radio"
                aria-checked={kind === k.kind}
                onClick={() => setKind(k.kind)}
                className={`rounded-2xl border-2 p-4 text-left ${kind === k.kind ? 'border-ink bg-paper' : 'border-ink/15 hover:border-ink/40'}`}
              >
                <span className="block text-[19px] font-semibold">{k.title}</span>
                <span className="mt-1 block text-[15px] text-ink-soft">{k.body}</span>
              </button>
            ))}
          </div>

          <div className="flex flex-col gap-3">
            <label className={`${btnGhost} w-fit cursor-pointer`}>
              {files.length ? 'Add more pages' : 'Add photos of the pages'}
              <input
                type="file"
                accept="image/*"
                multiple
                className="sr-only"
                onChange={(e) => {
                  setFiles((f) => [...f, ...Array.from(e.target.files ?? [])].slice(0, 10))
                  e.target.value = ''
                }}
              />
            </label>
            {files.length > 0 && (
              <ul className="flex flex-wrap gap-3">
                {files.map((f, i) => (
                  <li key={i} className="relative">
                    <img src={URL.createObjectURL(f)} alt={`Page ${i + 1}`} className="h-28 w-24 rounded-lg object-cover" />
                    <button
                      onClick={() => setFiles((all) => all.filter((_, j) => j !== i))}
                      className="absolute -top-2 -right-2 size-7 rounded-full bg-ink text-[14px] text-paper"
                      aria-label={`Remove page ${i + 1}`}
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <button className={`${btnPrimary} w-fit`} disabled={!files.length || reading} onClick={() => void read()}>
              {reading ? `Reading ${files.length} ${files.length === 1 ? 'page' : 'pages'}…` : 'Read the pages'}
            </button>
            {reading && <p className="text-[15px] text-ink-soft">This takes about half a minute for a few pages.</p>}
          </div>
        </>
      )}

      {problem && <p className="rounded-xl bg-hold/10 px-4 py-3 text-[16px] text-hold">{problem}</p>}

      {scan && (
        <section className="flex flex-col gap-4">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <p className="text-[17px]">
              Read <b>{scan.rows.length}</b> rows from {scan.photos.length} {scan.photos.length === 1 ? 'page' : 'pages'}.
              {scan.rows.some((r) => r.unsure) && <> Rows marked <span className="rounded bg-stamp/15 text-stamp px-1">check this</span> were hard to read.</>}
            </p>
            <div className="flex gap-2">
              {scan.photos.map((u, i) => (
                <a key={u} href={withToken(u)} target="_blank" rel="noreferrer" className="text-[15px] font-semibold underline">
                  Page {i + 1}
                </a>
              ))}
            </div>
          </div>

          {scan.problems?.map((p) => (
            <p key={p} role="alert" className="rounded-lg border-l-4 border-hold bg-hold/10 px-3 py-2 text-[17px]">{p}</p>
          ))}

          {scan.rows.length === 0 && <p className="text-[17px] text-ink-soft">No rows could be read. Try a straighter, brighter photo.</p>}

          {scan.kind === 'stock' && stock.length > 0 && <StockTable rows={stock} onChange={setStock} />}
          {scan.kind === 'khata' && khata.length > 0 && <KhataTable rows={khata} onChange={setKhata} />}

          <div className="flex flex-wrap gap-3">
            <button className={btnPrimary} disabled={!chosen.length || saving} onClick={() => void save()}>
              {saving ? 'Saving…' : `Save ${chosen.length} ${chosen.length === 1 ? 'row' : 'rows'}`}
            </button>
            <button className={btnGhost} onClick={reset} disabled={saving}>
              Start again
            </button>
          </div>
        </section>
      )}
    </div>
  )
}

function Read({ text, photo, unsure }: { text: string; photo: string | null; unsure: boolean }) {
  return (
    <div>
      <span className="text-[17px]" translate="no">
        {text}
      </span>
      <span className="mt-0.5 flex gap-2 text-[13px]">
        {photo && (
          <a href={withToken(photo)} target="_blank" rel="noreferrer" className="text-ink-soft underline">
            photo
          </a>
        )}
        {unsure && <span className="rounded bg-stamp/15 text-stamp px-1 font-semibold">check this</span>}
      </span>
    </div>
  )
}

function StockTable({ rows, onChange }: { rows: StockRow[]; onChange: (r: StockRow[]) => void }) {
  const set = (i: number, patch: Partial<StockRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] border-separate border-spacing-y-1 text-left">
        <thead className="text-[14px] text-ink-soft">
          <tr>
            <th className="w-10 px-2 font-semibold">Save</th>
            <th className="px-2 font-semibold">Written</th>
            <th className="px-2 font-semibold">Item</th>
            <th className="w-24 px-2 font-semibold">Count</th>
            <th className="w-24 px-2 font-semibold">Unit</th>
            <th className="w-28 px-2 font-semibold">Rate (₹)</th>
            <th className="w-24 px-2 text-right font-semibold">Now</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={`${r.unsure ? 'bg-stamp/5' : 'bg-paper'} ${r.include ? '' : 'opacity-50'}`}>
              <td className="rounded-l-lg px-2 py-2 align-top">
                <input type="checkbox" className="size-5" checked={r.include} onChange={(e) => set(i, { include: e.target.checked })} aria-label="Save this row" />
              </td>
              <td className="px-2 py-2 align-top">
                <Read text={r.read} photo={r.photo_url} unsure={r.unsure} />
              </td>
              <td className="px-2 py-2 align-top">
                <select className={input} value={r.sku} onChange={(e) => set(i, { sku: e.target.value })} aria-label="Which item">
                  {r.match && <option value={r.match.sku}>{r.match.name}</option>}
                  {r.candidates.map((c) => (
                    <option key={c.sku} value={c.sku}>
                      {c.name}
                    </option>
                  ))}
                  <option value="">New item…</option>
                </select>
                {!r.sku && (
                  <input className={`${input} mt-1.5`} value={r.name} onChange={(e) => set(i, { name: e.target.value })} aria-label="New item name" />
                )}
              </td>
              <td className="px-2 py-2 align-top">
                <input
                  className={input}
                  inputMode="numeric"
                  value={r.quantity ?? ''}
                  onChange={(e) => set(i, { quantity: e.target.value === '' ? null : Number(e.target.value) || 0 })}
                  aria-label="Count"
                />
              </td>
              <td className="px-2 py-2 align-top">
                <input className={input} value={r.unit} disabled={!!r.sku} onChange={(e) => set(i, { unit: e.target.value })} aria-label="Unit" />
              </td>
              <td className="px-2 py-2 align-top">
                <input
                  className={input}
                  inputMode="decimal"
                  value={r.rate ?? ''}
                  onChange={(e) => set(i, { rate: e.target.value === '' ? null : Number(e.target.value) || 0 })}
                  aria-label="Rate"
                />
              </td>
              <td className="rounded-r-lg px-2 py-2 text-right align-top text-[15px] text-ink-soft tabular-nums">
                {r.sku && r.match?.sku === r.sku ? r.match.stock_now : '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-[14px] text-ink-soft">
        Saving sets each item's stock to the count above. For a new item, the rate is used as its cost and price until you change them.
      </p>
    </div>
  )
}

function KhataTable({ rows, onChange }: { rows: KhataRow[]; onChange: (r: KhataRow[]) => void }) {
  const set = (i: number, patch: Partial<KhataRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-separate border-spacing-y-1 text-left">
        <thead className="text-[14px] text-ink-soft">
          <tr>
            <th className="w-10 px-2 font-semibold">Save</th>
            <th className="px-2 font-semibold">Written</th>
            <th className="px-2 font-semibold">Name</th>
            <th className="w-40 px-2 font-semibold">Who owes</th>
            <th className="w-32 px-2 font-semibold">Amount (₹)</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className={`${r.unsure ? 'bg-stamp/5' : 'bg-paper'} ${r.include ? '' : 'opacity-50'}`}>
              <td className="rounded-l-lg px-2 py-2 align-top">
                <input type="checkbox" className="size-5" checked={r.include} onChange={(e) => set(i, { include: e.target.checked })} aria-label="Save this row" />
              </td>
              <td className="px-2 py-2 align-top">
                <Read text={r.read} photo={r.photo_url} unsure={r.unsure} />
              </td>
              <td className="px-2 py-2 align-top">
                <input className={input} value={r.party} onChange={(e) => set(i, { party: e.target.value })} aria-label="Name" list={`party-${i}`} />
                <datalist id={`party-${i}`}>
                  {r.candidates.map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
                <span className="mt-0.5 block text-[13px] text-ink-soft">{r.known ? 'Already in your books' : 'New name'}</span>
              </td>
              <td className="px-2 py-2 align-top">
                <select className={input} value={r.side} onChange={(e) => set(i, { side: e.target.value as KhataRow['side'] })} aria-label="Who owes">
                  <option value="owes_us">They owe us</option>
                  <option value="we_owe">We owe them</option>
                </select>
              </td>
              <td className="rounded-r-lg px-2 py-2 align-top">
                <input
                  className={input}
                  inputMode="decimal"
                  value={r.amount ?? ''}
                  onChange={(e) => set(i, { amount: e.target.value === '' ? null : Number(e.target.value) || 0 })}
                  aria-label="Amount"
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
