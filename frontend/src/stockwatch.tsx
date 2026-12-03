// "Stock to watch" on the manager desk: the quick list (bars) or a full table
// with every number in its own column. The choice is remembered.
import { useMemo, useState } from 'react'
import { Link } from './router'
import { rupees } from './ui'

export interface StockRow {
  sku: string
  name: string
  unit: string
  on_hand: number
  reserved: number
  available: number
  avg_cost?: string
  unit_price?: string
  value?: string
}

type View = 'list' | 'table'
type SortKey = 'name' | 'on_hand' | 'reserved' | 'available' | 'avg_cost' | 'unit_price' | 'value'

const COLUMNS: { key: SortKey; label: string; num: boolean; title?: string }[] = [
  { key: 'name', label: 'Item', num: false },
  { key: 'on_hand', label: 'On hand', num: true, title: 'Physically in the warehouse' },
  { key: 'reserved', label: 'Packed', num: true, title: 'Packed for shipments, not yet gone' },
  { key: 'available', label: 'Available', num: true, title: 'On hand minus packed' },
  { key: 'avg_cost', label: 'Avg cost', num: true, title: 'Average purchase cost per unit' },
  { key: 'unit_price', label: 'Sells at', num: true, title: 'Selling price per unit' },
  { key: 'value', label: 'Stock value', num: true, title: 'On hand × average cost' },
]

const num = (r: StockRow, k: SortKey) => (k === 'name' ? 0 : Number(r[k] ?? 0))

export function StockWatch(props: {
  rows: StockRow[]
  low: number
  limit?: number
  stockValue?: string
  /** Narrow column (overview): quantities only; costs live on the Stock page. */
  compact?: boolean
  onAdd: (sku?: string) => void
}) {
  const { rows, low, limit, stockValue, compact, onAdd } = props
  const [view, setViewState] = useState<View>(() => (localStorage.getItem('kaam-stock-view') as View) || 'list')
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: 'available', desc: false })
  const [q, setQ] = useState('')
  const setView = (v: View) => {
    setViewState(v)
    localStorage.setItem('kaam-stock-view', v)
  }

  const byLowest = useMemo(() => [...rows].sort((x, y) => x.available - y.available).slice(0, limit), [rows, limit])
  const tableRows = useMemo(() => {
    const found = rows.filter((r) => !q || `${r.name} ${r.sku}`.toLowerCase().includes(q.toLowerCase()))
    const dir = sort.desc ? -1 : 1
    return found.sort((x, y) =>
      sort.key === 'name' ? dir * x.name.localeCompare(y.name) : dir * (num(x, sort.key) - num(y, sort.key)) || x.name.localeCompare(y.name),
    )
  }, [rows, q, sort])
  const hasCost = !compact && rows.some((r) => r.avg_cost !== undefined)
  const columns = hasCost ? COLUMNS : COLUMNS.slice(0, 4)
  const pad = compact ? 'px-2' : 'px-3'

  return (
    <section aria-label="Stock to watch">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Stock to watch</h2>
        <div className="flex items-center gap-2">
          <div className="flex rounded-full bg-floor-deep p-0.5 text-[14px]" role="group" aria-label="Show stock as">
            {(['list', 'table'] as const).map((v) => (
              <button
                key={v}
                aria-pressed={view === v}
                onClick={() => setView(v)}
                className={`rounded-full px-3 py-1 font-medium ${view === v ? 'bg-paper shadow-sm' : 'text-ink-soft hover:text-ink'}`}
              >
                {v === 'list' ? 'List' : 'Table'}
              </button>
            ))}
          </div>
          <button onClick={() => onAdd()} className="rounded-lg bg-ink px-4 py-2 text-[15px] font-semibold text-paper">
            Add stock
          </button>
        </div>
      </div>

      {view === 'list' ? (
        <>
          <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
            {byLowest.map((r) => {
              const isLow = r.available < low
              return (
                <li key={r.sku} className="flex items-center gap-3 py-2.5">
                  <span className="min-w-0 flex-1 truncate text-[16px]">{r.name}</span>
                  <span className="hidden h-1.5 w-20 overflow-hidden rounded-full bg-ink/10 sm:block" aria-hidden>
                    <span className={`block h-full ${isLow ? 'bg-hold' : 'bg-ink/50'}`} style={{ width: `${Math.min(100, r.available)}%` }} />
                  </span>
                  <span className={`w-24 text-right text-[16px] tabular-nums ${isLow ? 'font-semibold text-hold' : ''}`}>
                    {r.available} {r.unit}
                  </span>
                  <AddButton name={r.name} onClick={() => onAdd(r.sku)} />
                </li>
              )
            })}
          </ul>
          <p className="mt-2 text-sm text-ink-soft">
            Lowest available first. Red is under {low}.{stockValue && <> All stock is worth {rupees(stockValue)} at cost.</>}
          </p>
        </>
      ) : (
        <>
          <label className="sr-only" htmlFor="stock-table-search">
            Search stock
          </label>
          <input
            id="stock-table-search"
            className="mb-2 w-full rounded-lg border-2 border-ink/15 bg-paper px-3 py-2 text-[15px] outline-none focus:border-ink"
            placeholder="Search by name or SKU"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <div className="max-h-[560px] overflow-auto bg-paper">
            <table className={`w-full border-collapse text-[15px] ${hasCost ? 'min-w-[720px]' : ''}`}>
              <caption className="sr-only">All stock, one row per item. Select a column heading to sort.</caption>
              <thead className="sticky top-0 z-10 bg-paper shadow-[0_1px_0_rgb(28_36_51/0.15)]">
                <tr>
                  {columns.map((c) => {
                    const active = sort.key === c.key
                    return (
                      <th
                        key={c.key}
                        scope="col"
                        aria-sort={active ? (sort.desc ? 'descending' : 'ascending') : 'none'}
                        className={`${pad} py-2 font-semibold whitespace-nowrap ${c.num ? 'text-right' : 'text-left'}`}
                      >
                        <button
                          title={c.title}
                          onClick={() => setSort({ key: c.key, desc: active ? !sort.desc : c.num })}
                          className={`inline-flex items-center gap-1 ${active ? 'text-ink' : 'text-ink-soft hover:text-ink'}`}
                        >
                          {c.label}
                          <span aria-hidden className="w-2 text-[11px]">{active ? (sort.desc ? '▼' : '▲') : ''}</span>
                        </button>
                      </th>
                    )
                  })}
                  <th scope="col" className="w-10 px-2">
                    <span className="sr-only">Add stock</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {tableRows.map((r) => {
                  const isLow = r.available < low
                  const cost = Number(r.avg_cost ?? 0)
                  const sell = Number(r.unit_price ?? 0)
                  return (
                    <tr key={r.sku} className="hover:bg-floor/60">
                      <th scope="row" className={`${hasCost ? 'min-w-[150px]' : ''} ${pad} py-2 text-left font-normal`}>
                        <span className="block">{r.name}</span>
                        <span className="text-[13px] text-ink-soft">{r.sku}</span>
                      </th>
                      <td className={`${pad} py-2 text-right tabular-nums`}>{r.on_hand}</td>
                      <td className={`${pad} py-2 text-right tabular-nums text-ink-soft`}>{r.reserved || '–'}</td>
                      <td className={`${pad} py-2 text-right tabular-nums whitespace-nowrap ${isLow ? 'font-semibold text-hold' : ''}`}>
                        {r.available} {r.unit}
                        {isLow && <span className="sr-only"> (low)</span>}
                      </td>
                      {hasCost && (
                        <>
                          <td className={`${pad} py-2 text-right tabular-nums`}>{cost ? rupees(r.avg_cost!) : '–'}</td>
                          <td className={`${pad} py-2 text-right tabular-nums`} title={cost && sell ? `Margin ${Math.round(((sell - cost) / sell) * 100)}%` : undefined}>
                            {sell ? rupees(r.unit_price!) : '–'}
                          </td>
                          <td className={`${pad} py-2 text-right tabular-nums`}>{rupees(r.value ?? '0')}</td>
                        </>
                      )}
                      <td className="px-2 py-1.5">
                        <AddButton name={r.name} onClick={() => onAdd(r.sku)} />
                      </td>
                    </tr>
                  )
                })}
                {tableRows.length === 0 && (
                  <tr>
                    <td colSpan={columns.length + 1} className={`${pad} py-3 text-ink-soft`}>
                      Nothing matches “{q}”.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-sm text-ink-soft">
            {tableRows.length} items. Red is under {low} available. Select a heading to sort.
            {stockValue && <> All stock is worth {rupees(stockValue)} at cost.</>}
            {compact && rows.some((r) => r.avg_cost !== undefined) && (
              <>
                {' '}
                <Link to="/manager/stock" className="font-semibold text-ink underline underline-offset-2">
                  Costs and value per item
                </Link>
              </>
            )}
          </p>
        </>
      )}
    </section>
  )
}

function AddButton({ name, onClick }: { name: string; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-label={`Add stock for ${name}`}
      className="grid size-8 shrink-0 place-items-center rounded-full border-2 border-ink/20 text-lg leading-none font-semibold hover:border-ink"
    >
      +
    </button>
  )
}
