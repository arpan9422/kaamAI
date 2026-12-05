/** The manager's desk on the homepage: a working copy with sample data. Nothing here talks
 *  to the server; every number is made up for the demo and labelled as such. */

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Stamp } from './ui'

type Page = 'Overview' | 'Money' | 'Stock' | 'Reorder' | 'Insights' | 'Team'
const PAGES: Page[] = ['Overview', 'Money', 'Stock', 'Reorder', 'Insights', 'Team']

type Line = { at: string; who: string; what: string; tone?: 'hold' | 'stamp' }

const START_FEED: Line[] = [
  { at: '05:47 pm', who: 'Sunita', what: 'Goods in: 20 bag Toor Dal from Shree Traders' },
  { at: '05:44 pm', who: 'Ramesh', what: 'Dispatched 45 cartons Glucose Biscuits to Pune, shipment 31' },
  { at: '05:40 pm', who: 'Ramesh', what: 'Payment received: Rs 5,000 from Sharma Traders' },
]

/** What happens on the floor while you watch, one every few seconds. */
const LATER: { line: Line; add: Partial<Totals> }[] = [
  { line: { at: '05:52 pm', who: 'Ramesh', what: 'Dispatched 20 bag Basmati Rice to Nashik, shipment 32' }, add: { shipments: 1, dispatched: 24000 } },
  { line: { at: '05:53 pm', who: 'Rules', what: 'Stopped a repeat of shipment 32 from Ramesh’s phone (duplicate)', tone: 'hold' }, add: { stopped: 1 } },
  { line: { at: '05:55 pm', who: 'Sunita', what: 'Payment received: Rs 8,500 from Patil Kirana Stores' }, add: { collected: 8500 } },
  { line: { at: '05:58 pm', who: 'Sunita', what: 'Camera count: 43 bags of cement, order says 60. Asked her to count again', tone: 'hold' }, add: { stopped: 1 } },
  { line: { at: '06:01 pm', who: 'Ramesh', what: 'Dispatched 12 tin Sunflower Oil to Satara, shipment 33' }, add: { shipments: 1, dispatched: 21600 } },
]

type Totals = { shipments: number; dispatched: number; collected: number; stopped: number }

const rs = (n: number) => 'Rs ' + n.toLocaleString('en-IN')

export function DeskDemo() {
  const [page, setPage] = useState<Page>('Overview')
  const [feed, setFeed] = useState<Line[]>(START_FEED)
  const [totals, setTotals] = useState<Totals>({ shipments: 12, dispatched: 184300, collected: 42000, stopped: 3 })
  const [approval, setApproval] = useState<'waiting' | 'approved' | 'rejected'>('waiting')
  const [fresh, setFresh] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const next = useRef(0)

  // The floor keeps working while the desk is on screen; it pauses when scrolled away.
  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let timer = 0
    let visible = false
    const tick = () => {
      if (!visible || next.current >= LATER.length) return
      const { line, add } = LATER[next.current++]
      setFeed((f) => [line, ...f])
      setFresh(line.at)
      setTotals((t) => ({
        shipments: t.shipments + (add.shipments ?? 0), dispatched: t.dispatched + (add.dispatched ?? 0),
        collected: t.collected + (add.collected ?? 0), stopped: t.stopped + (add.stopped ?? 0),
      }))
      timer = window.setTimeout(tick, 4200)
    }
    const io = new IntersectionObserver(([e]) => {
      const was = visible
      visible = e.isIntersecting
      if (visible && !was && !reduced) timer = window.setTimeout(tick, 2200)
      if (!visible) window.clearTimeout(timer)
    }, { threshold: 0.35 })
    if (box.current) io.observe(box.current)
    return () => { io.disconnect(); window.clearTimeout(timer) }
  }, [])

  const decide = (ok: boolean) => {
    setApproval(ok ? 'approved' : 'rejected')
    const line: Line = ok
      ? { at: 'now', who: 'You', what: 'Approved Rs 61,500 to Nashik. Ramesh’s phone said: “Manager ne approve kar diya.”', tone: 'stamp' }
      : { at: 'now', who: 'You', what: 'Rejected Rs 61,500 to Nashik. Ramesh’s phone said: “Manager ne mana kar diya.”', tone: 'hold' }
    setFeed((f) => [line, ...f])
    setFresh('now')
    if (ok) setTotals((t) => ({ ...t, shipments: t.shipments + 1, dispatched: t.dispatched + 61500 }))
  }

  return (
    <div ref={box} className="grid min-h-[560px] grid-cols-[minmax(0,1fr)] grid-rows-[auto_1fr] overflow-hidden bg-paper lg:grid-cols-[210px_1fr] lg:grid-rows-1">
      <nav aria-label="Desk pages (sample)" className="min-w-0 border-b border-ink/10 p-3 lg:border-r lg:border-b-0 lg:p-5">
        <span translate="no" className="hidden font-stencil text-[26px] lg:block">KaamAI</span>
        <ul className="flex gap-1 overflow-x-auto lg:mt-5 lg:block lg:space-y-1">
          {PAGES.map((p) => (
            <li key={p}>
              <button type="button" onClick={() => setPage(p)} aria-current={page === p ? 'page' : undefined}
                className={`w-full rounded-md px-3 py-1.5 text-left text-[16px] whitespace-nowrap transition-colors ${page === p ? 'bg-floor font-semibold text-ink' : 'text-ink-soft hover:bg-floor/60 hover:text-ink'}`}>
                {p}
                {p === 'Overview' && approval === 'waiting' && <span className="ml-2 rounded-full bg-hazard px-1.5 text-[12px] font-semibold text-on-hazard">1</span>}
              </button>
            </li>
          ))}
        </ul>
        <p className="mt-6 hidden rounded-md border border-dashed border-ink/25 px-3 py-2 text-[13px] text-ink-soft lg:block">
          Sample data. Click around; nothing is saved.
        </p>
      </nav>
      <div className="min-w-0 p-5 sm:p-6">
        {page === 'Overview' && <Overview totals={totals} feed={feed} fresh={fresh} approval={approval} decide={decide} />}
        {page === 'Money' && <Money />}
        {page === 'Stock' && <Stock />}
        {page === 'Reorder' && <Reorder />}
        {page === 'Insights' && <Insights />}
        {page === 'Team' && <Team />}
      </div>
    </div>
  )
}

function Heading({ children, note }: { children: ReactNode; note?: string }) {
  return (
    <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="text-[22px] font-semibold">{children}</h3>
      {note && <p className="text-[14px] text-ink-soft">{note}</p>}
    </div>
  )
}

function Overview(props: { totals: Totals; feed: Line[]; fresh: string | null; approval: 'waiting' | 'approved' | 'rejected'; decide: (ok: boolean) => void }) {
  const { totals, feed, fresh, approval, decide } = props
  return (
    <>
      <div className="grid grid-cols-2 gap-4 border-b border-ink/10 pb-5 sm:grid-cols-4">
        {([[String(totals.shipments), 'shipments today'], [rs(totals.dispatched), 'dispatched'], [rs(totals.collected), 'collected'], [String(totals.stopped), 'stopped by rules']] as const).map(([v, l]) => (
          <div key={l}>
            <p className="text-[26px] font-semibold tabular-nums">{v}</p>
            <p className="text-[15px] text-ink-soft">{l}</p>
          </div>
        ))}
      </div>
      <div className="mt-5 grid gap-6 xl:grid-cols-[1fr_300px]">
        <div className="min-w-0">
          <div className={`rounded-lg border-l-4 bg-floor/60 p-4 ${approval === 'waiting' ? 'border-hazard' : approval === 'approved' ? 'border-stamp' : 'border-hold'}`}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[15px] text-ink-soft">{approval === 'waiting' ? 'Waiting for you' : 'Decided'}</p>
                <p className="text-[18px] font-semibold">Ramesh: 20 bag basmati + 10 tin oil to Nashik</p>
                <p className="text-[15px] text-ink-soft">Rs 61,500 is above his Rs 50,000 limit</p>
              </div>
              {approval === 'waiting' ? (
                <div className="flex gap-2">
                  <button type="button" onClick={() => decide(true)} className="rounded-md bg-go px-4 py-2 text-[16px] font-semibold text-paper hover:opacity-90">Approve</button>
                  <button type="button" onClick={() => decide(false)} className="rounded-md border-2 border-ink/25 px-4 py-2 text-[16px] hover:border-ink">Reject</button>
                </div>
              ) : (
                <div className="origin-right scale-75"><Stamp text={approval === 'approved' ? 'APPROVED' : 'REJECTED'} tone={approval === 'approved' ? 'stamp' : 'hold'} /></div>
              )}
            </div>
          </div>
          <p className="mt-5 flex items-center gap-2 text-[15px] text-ink-soft">
            <span className="size-2 rounded-full bg-go waiting" aria-hidden /> On the floor now (sample)
          </p>
          <ul className="mt-2 space-y-2.5" aria-live="polite">
            {feed.slice(0, 6).map((l) => (
              <li key={l.at + l.what} className={`flex gap-3 rounded-md px-2 py-1 text-[16px] transition-colors duration-1000 ${fresh === l.at ? 'bg-hazard/20' : ''}`}>
                <span className={`mt-2 size-2 shrink-0 rounded-full ${l.tone === 'hold' ? 'bg-hold' : l.tone === 'stamp' ? 'bg-stamp' : 'bg-go'}`} aria-hidden />
                <span className="w-[72px] shrink-0 text-ink-soft tabular-nums">{l.at}</span>
                <span><b>{l.who}</b> {l.what}</span>
              </li>
            ))}
          </ul>
        </div>
        <Ask />
      </div>
    </>
  )
}

const ANSWERS: [RegExp, string][] = [
  [/profit|munafa|मुनाफ|नफा/i, 'Aaj ka profit ab tak Rs 18,240 hai. Kharcha Rs 4,500 ghata ke. Sabse zyada munafa Basmati Rice par.'],
  [/stock|maal|kitna|kitne|स्टॉक/i, 'Sugar 50 kg: 6 bag bache hain, 3 din ka maal. Cow Ghee 15 kg: 9 tin. Baaki sab theek hai.'],
  [/udhaar|baaki|owe|due|पैसे/i, 'Sabse zyada baaki: Sharma Traders Rs 32,000 (18 din), Gupta General Rs 14,500 (9 din).'],
  [/approv|pending|ruka/i, 'Ek approval ruka hai: Ramesh ka Rs 61,500 Nashik dispatch. Overview par Approve ya Reject karein.'],
]
const ASK_CHIPS = ['Aaj ka profit batao', 'Kaunsa maal kam hai?', 'Kiska paisa baaki hai?']

function Ask() {
  const [q, setQ] = useState('')
  const [a, setA] = useState<{ q: string; text: string } | null>(null)
  const ask = (text: string) => {
    const hit = ANSWERS.find(([re]) => re.test(text))
    setA({ q: text, text: hit ? hit[1] : 'In your store, Gemini answers this from your own entries. This sample only knows profit, stock, money owed and approvals.' })
    setQ('')
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (q.trim()) ask(q.trim())
  }
  return (
    <aside className="rounded-lg bg-floor/60 p-4">
      <p className="text-[15px] font-semibold">Ask the desk</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {ASK_CHIPS.map((c) => (
          <button key={c} type="button" onClick={() => ask(c)} translate="no"
            className="rounded-full border border-ink/20 bg-paper px-2.5 py-1 text-[14px] hover:border-ink">{c}</button>
        ))}
      </div>
      <form onSubmit={submit} className="mt-3 flex gap-2">
        <label className="sr-only" htmlFor="desk-ask">Question</label>
        <input id="desk-ask" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type in any language"
          className="min-w-0 flex-1 rounded-md border border-ink/20 bg-paper px-3 py-2 text-[15px] placeholder:text-ink-soft focus:border-ink focus:outline-none" />
        <button type="submit" className="rounded-md bg-ink px-3 py-2 text-[15px] font-semibold text-paper">Ask</button>
      </form>
      {a && (
        <div className="mt-3 space-y-2 text-[15px]" aria-live="polite">
          <p className="ml-auto w-fit rounded-lg rounded-br-sm bg-ink px-3 py-1.5 text-paper" translate="no">{a.q}</p>
          <p className="rounded-lg rounded-bl-sm bg-paper px-3 py-2" translate="no">{a.text}</p>
        </div>
      )}
    </aside>
  )
}

const OWED = [
  { party: 'Sharma Traders', amount: 32000, days: 18 },
  { party: 'Gupta General Store', amount: 14500, days: 9 },
  { party: 'Patil Kirana Stores', amount: 9800, days: 4 },
  { party: 'Shree Traders (we owe)', amount: -27000, days: 6 },
]

function Money() {
  const [sent, setSent] = useState<string[]>([])
  return (
    <>
      <Heading note="Sample data">Money</Heading>
      <div className="grid grid-cols-3 gap-4 border-b border-ink/10 pb-5">
        {[['Rs 1,84,300', 'sales today'], ['Rs 18,240', 'profit today'], ['Rs 4,500', 'expenses']].map(([v, l]) => (
          <div key={l}><p className="text-[24px] font-semibold tabular-nums">{v}</p><p className="text-[15px] text-ink-soft">{l}</p></div>
        ))}
      </div>
      <table className="mt-4 w-full text-left text-[16px]">
        <caption className="mb-2 text-left text-[15px] text-ink-soft">Money owed</caption>
        <thead className="text-[14px] text-ink-soft">
          <tr><th className="py-1 font-normal">Party</th><th className="py-1 text-right font-normal">Amount</th><th className="py-1 text-right font-normal">Days</th><th /></tr>
        </thead>
        <tbody className="divide-y divide-ink/10">
          {OWED.map((o) => (
            <tr key={o.party}>
              <td className="py-2.5">{o.party}</td>
              <td className={`py-2.5 text-right tabular-nums ${o.amount < 0 ? 'text-hold' : ''}`}>{rs(Math.abs(o.amount))}</td>
              <td className={`py-2.5 text-right tabular-nums ${o.days > 14 ? 'font-semibold text-hold' : ''}`}>{o.days}</td>
              <td className="py-2.5 pl-3 text-right">
                {o.amount > 0 && (sent.includes(o.party)
                  ? <span className="text-[14px] text-go">Reminder sent</span>
                  : <button type="button" onClick={() => setSent((s) => [...s, o.party])} className="rounded-md border border-ink/20 px-2.5 py-1 text-[14px] hover:border-ink">Remind</button>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

const STOCK = [
  { name: 'Sugar 50 kg bag', left: 6, days: 3 },
  { name: 'Cow Ghee 15 kg tin', left: 9, days: 5 },
  { name: 'Basmati Rice 25 kg bag', left: 64, days: 21 },
  { name: 'Glucose Biscuits (carton of 48)', left: 210, days: 18 },
  { name: 'Sunflower Oil 15 L tin', left: 38, days: 12 },
  { name: 'Toor Dal 30 kg bag', left: 52, days: 26 },
  { name: 'Milk Powder 1 kg', left: 14, days: 7 },
]

function Stock() {
  const [q, setQ] = useState('')
  const rows = STOCK.filter((s) => s.name.toLowerCase().includes(q.toLowerCase())).sort((a, b) => a.days - b.days)
  return (
    <>
      <Heading note="Sample data. Sorted by days left">Stock</Heading>
      <label className="sr-only" htmlFor="desk-stock">Find a product</label>
      <input id="desk-stock" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a product"
        className="w-full max-w-xs rounded-md border border-ink/20 bg-paper px-3 py-2 text-[15px] placeholder:text-ink-soft focus:border-ink focus:outline-none" />
      <ul className="mt-4 space-y-3">
        {rows.map((s) => (
          <li key={s.name} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 text-[16px]">
            <span>{s.name}</span>
            <span className={`tabular-nums ${s.days <= 5 ? 'font-semibold text-hold' : 'text-ink-soft'}`}>{s.left} left · {s.days} days</span>
            <span className="col-span-2 h-2 rounded-full bg-floor">
              <span className={`block h-2 rounded-full ${s.days <= 5 ? 'bg-hold' : 'bg-stamp'}`} style={{ width: `${Math.min(100, (s.days / 30) * 100)}%` }} />
            </span>
          </li>
        ))}
        {!rows.length && <li className="text-[16px] text-ink-soft">No product matches “{q}”.</li>}
      </ul>
    </>
  )
}

const REORDER = [
  { name: 'Cow Ghee 15 kg tin', base: 32, q: 50, why: 'Sankranti in 40 days: ghee and til sell more' },
  { name: 'Milk Powder 1 kg', base: 19, q: 28, why: 'New Year baking and tea' },
  { name: 'Sugar 50 kg bag', base: 2, q: 4, why: 'Christmas sweets' },
]

function Reorder() {
  const [qty, setQty] = useState(REORDER.map((r) => r.q))
  const [sent, setSent] = useState(false)
  const bump = (i: number, d: number) => setQty((q) => q.map((v, j) => (j === i ? Math.max(0, v + d) : v)))
  return (
    <>
      <Heading note="Sample data. Planned by Gemini">Reorder</Heading>
      <ul className="divide-y divide-ink/10">
        {REORDER.map((r, i) => (
          <li key={r.name} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div className="min-w-0">
              <p className="text-[17px] font-semibold">{r.name}</p>
              <p className="text-[14px] text-stamp">{r.why} (sales alone: {r.base})</p>
            </div>
            <div className="flex items-center gap-1.5" role="group" aria-label={`Quantity for ${r.name}`}>
              <button type="button" disabled={sent} onClick={() => bump(i, -1)} aria-label="One less" className="size-9 rounded-md border border-ink/20 text-[18px] hover:border-ink disabled:opacity-40">−</button>
              <span className="w-10 text-center text-[18px] font-semibold tabular-nums" aria-live="polite">{qty[i]}</span>
              <button type="button" disabled={sent} onClick={() => bump(i, 1)} aria-label="One more" className="size-9 rounded-md border border-ink/20 text-[18px] hover:border-ink disabled:opacity-40">+</button>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex items-center gap-4">
        {sent ? (
          <>
            <Stamp text="ORDERED" tone="stamp" />
            <button type="button" onClick={() => setSent(false)} className="text-[15px] text-ink-soft underline">Undo</button>
          </>
        ) : (
          <button type="button" onClick={() => setSent(true)} className="rounded-md bg-go px-4 py-2 text-[16px] font-semibold text-paper hover:opacity-90">
            Approve and send to suppliers
          </button>
        )}
      </div>
    </>
  )
}

/** 14 days of actions: saved (violet) and stopped by the rules (red). */
const DAYS = [
  [31, 2], [28, 1], [35, 3], [40, 2], [22, 0], [18, 1], [37, 4],
  [42, 2], [39, 3], [33, 1], [45, 5], [27, 2], [36, 1], [41, 3],
]
const REASONS: [string, number][] = [['Duplicate', 11], ['Above the rupee limit', 8], ['Not enough stock', 6], ['Price jump from last purchase', 4], ['Camera count did not match', 3]]

function Insights() {
  const [hover, setHover] = useState<number | null>(null)
  const max = Math.max(...DAYS.map(([a, b]) => a + b))
  const label = (i: number) => {
    const d = new Date(2026, 10, 22 + i)
    return d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  }
  return (
    <>
      <Heading note="Sample data, last 14 days">Insights</Heading>
      <div className="flex flex-wrap items-center gap-4 text-[14px] text-ink-soft">
        <span className="flex items-center gap-1.5"><span className="size-3 rounded-sm bg-stamp" /> Saved</span>
        <span className="flex items-center gap-1.5"><span className="size-3 rounded-sm bg-hold" /> Stopped by rules</span>
        <span className="ml-auto">By voice 82% · by tap 18%</span>
      </div>
      <div className="relative mt-3">
        <div className="flex h-44 items-end gap-1.5 border-b border-ink/20" onMouseLeave={() => setHover(null)}>
          {DAYS.map(([saved, stopped], i) => (
            <button key={i} type="button" className="group flex h-full flex-1 flex-col justify-end focus:outline-none"
              onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
              aria-label={`${label(i)}: ${saved} saved, ${stopped} stopped`}>
              <span className={`block rounded-t-[4px] bg-hold transition-opacity ${hover !== null && hover !== i ? 'opacity-40' : ''}`} style={{ height: `${(stopped / max) * 100}%` }} />
              <span className={`mt-[2px] block bg-stamp transition-opacity group-focus-visible:outline-2 group-focus-visible:outline-ink ${stopped ? '' : 'rounded-t-[4px]'} ${hover !== null && hover !== i ? 'opacity-40' : ''}`} style={{ height: `${(saved / max) * 100}%` }} />
            </button>
          ))}
        </div>
        {hover !== null && (
          <div role="status" className="pointer-events-none absolute -top-2 z-10 -translate-x-1/2 -translate-y-full rounded-md bg-ink px-3 py-1.5 text-[14px] whitespace-nowrap text-paper shadow-lg"
            style={{ left: `${((hover + 0.5) / DAYS.length) * 100}%` }}>
            <b>{label(hover)}</b> · {DAYS[hover][0]} saved · {DAYS[hover][1]} stopped
          </div>
        )}
        <div className="mt-1 flex justify-between text-[13px] text-ink-soft"><span>{label(0)}</span><span>{label(DAYS.length - 1)}</span></div>
      </div>
      <p className="mt-5 text-[15px] text-ink-soft">Why the rules stepped in</p>
      <ul className="mt-2 space-y-2">
        {REASONS.map(([why, n]) => (
          <li key={why} className="grid grid-cols-[minmax(0,220px)_1fr_auto] items-center gap-3 text-[15px]">
            <span>{why}</span>
            <span className="h-2 rounded-full bg-floor"><span className="block h-2 rounded-full bg-hold" style={{ width: `${(n / REASONS[0][1]) * 100}%` }} /></span>
            <span className="tabular-nums">{n}</span>
          </li>
        ))}
      </ul>
    </>
  )
}

const TEAM = [
  { name: 'Anil', role: 'Manager', limit: 'No limit', on: true },
  { name: 'Ramesh', role: 'Dock lead', limit: 'Rs 50,000 a shipment', on: true },
  { name: 'Sunita', role: 'Stock keeper', limit: 'Rs 25,000 a receipt', on: true },
  { name: 'Imran', role: 'Loader', limit: 'Rs 10,000 a shipment', on: false },
]

function Team() {
  return (
    <>
      <Heading note="Sample data">Team</Heading>
      <ul className="divide-y divide-ink/10">
        {TEAM.map((t) => (
          <li key={t.name} className="flex flex-wrap items-center justify-between gap-2 py-3 text-[16px]">
            <span className="flex items-center gap-2.5">
              <span className={`size-2.5 rounded-full ${t.on ? 'bg-go' : 'bg-ink/25'}`} aria-hidden />
              <b>{t.name}</b> <span className="text-ink-soft">{t.role}</span>
            </span>
            <span className="text-ink-soft">{t.limit}{t.on ? '' : ' · off today'}</span>
          </li>
        ))}
      </ul>
      <p className="mt-4 text-[15px] text-ink-soft">New people join by scanning the store’s QR code; you pick their position and limits.</p>
    </>
  )
}
