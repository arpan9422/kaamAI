// The platform admin page (/admin): every store, its people, who added whom, and AI credits.
// Signed in with the admin key only (not a store sign-in). The token lives in this tab only.
import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { ACTION_LABEL, UsageChart, type CreditBalance } from './credits'
import { navigate, segments, usePath } from './router'
import { ThemeSwitch } from './theme'

const TOKEN = 'kaam-admin-token'
const n = (v: number) => v.toLocaleString('en-IN')

class SignedOut extends Error {}

async function adminFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  const token = sessionStorage.getItem(TOKEN)
  const r = await fetch(url, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  })
  if (r.status === 401) {
    sessionStorage.removeItem(TOKEN)
    throw new SignedOut()
  }
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Something went wrong. Try again.')
  return body as T
}

function ago(iso: string | null): string {
  if (!iso) return 'Never'
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 2) return 'Just now'
  if (mins < 60) return `${mins} min ago`
  const h = Math.round(mins / 60)
  if (h < 24) return `${h} h ago`
  const d = Math.round(h / 24)
  return d < 31 ? `${d} ${d === 1 ? 'day' : 'days'} ago` : new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "7 Dec 2026, 2:42:15 pm": the exact moment, to the second. */
const exactTime = (iso: string) =>
  new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' })

const date = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'

// ---------------------------------------------------------------- types

interface Overview {
  stores: number
  people: number
  memberships: Record<'active' | 'pending' | 'revoked' | 'rejected', number>
  active: Record<'day' | 'week' | 'month', number>
  never_signed_in: number
  used: Record<'day' | 'week' | 'month', { credits: number; times: number }>
  granted: number
  usage: { day: string; action: string; credits: number; times: number }[]
  joins: { day: string; count: number }[]
}

type Bal = Pick<CreditBalance, 'trial' | 'paid' | 'total' | 'trial_days_left' | 'paused' | 'low'>

interface StoreRow {
  id: number
  code: string
  name: string
  city: string | null
  created_at: string
  owner: string | null
  people: number
  pending: number
  active_week: number
  last_seen_at: string | null
  credits: Bal | null
  used_30d: number
}

interface Person {
  membership_id: number
  employee_id: number
  name: string
  email: string | null
  phone: string | null
  login_id: string | null
  position: string
  tier: 'owner' | 'manager' | 'floor'
  status: string
  requested_at: string
  joined_at: string | null
  last_seen_at: string | null
  added_by: string | null
  how: string
  credits_30d: number
  last_sign_in: { at: string; device: string } | null
  ai_actions_30d: number
}

interface StoreDetail {
  store: { id: number; code: string; name: string; city: string | null; address: string | null; phone: string | null; gstin: string | null; created_at: string; created_by: string | null }
  positions: { id: number; name: string; tier: string; permissions: string[]; limits: Record<string, number>; people: number }[]
  people: Person[]
  credits: {
    balance: CreditBalance
    usage: { day: string; action: string; credits: number; times: number }[]
    recent: { id: number; at: string; kind: string; action: string | null; delta: number; balance_after: number; note: string | null }[]
  }
  unattributed_30d: { credits: number; times: number }
}

// ---------------------------------------------------------------- page

export default function AdminPage() {
  const path = usePath()
  const [, sub, id] = segments(path)
  const [signedIn, setSignedIn] = useState(() => !!sessionStorage.getItem(TOKEN))
  const out = useCallback(() => {
    sessionStorage.removeItem(TOKEN)
    setSignedIn(false)
  }, [])

  useEffect(() => {
    document.title = 'KaamAI · Admin'
  }, [])

  if (!signedIn) return <AdminLogin onIn={() => setSignedIn(true)} />
  return (
    <div className="min-h-dvh">
      <header className="bg-paper">
        <div className="mx-auto flex max-w-[1240px] items-center gap-4 px-5 py-3">
          <a href="/admin" onClick={(e) => { e.preventDefault(); navigate('/admin') }} className="font-stencil text-[28px] leading-none">
            KaamAI
          </a>
          <span className="rounded bg-ink px-2 py-0.5 text-[13px] font-semibold text-paper">Admin</span>
          <span className="flex-1" />
          <ThemeSwitch />
          <button onClick={out} className="whitespace-nowrap rounded-lg border border-ink/20 px-3 py-1.5 text-[14px] font-semibold">
            Sign out
          </button>
        </div>
        <div className="hazard-tape h-1.5" aria-hidden />
      </header>
      <main className="mx-auto max-w-[1240px] px-5 py-8">
        {sub === 'store' && id ? <StoreView id={Number(id)} onOut={out} /> : <Home onOut={out} />}
      </main>
    </div>
  )
}

function AdminLogin({ onIn }: { onIn: () => void }) {
  const [key, setKey] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr('')
    try {
      const r = await adminFetch<{ token: string }>('/api/admin/login', { method: 'POST', body: JSON.stringify({ key }) })
      sessionStorage.setItem(TOKEN, r.token)
      onIn()
    } catch (x) {
      setErr(x instanceof SignedOut ? 'That admin key is wrong.' : (x as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="grid min-h-dvh place-items-center px-5">
      <form onSubmit={submit} className="w-full max-w-[380px] bg-paper px-6 py-7">
        <p className="font-stencil text-[44px] leading-none">KaamAI</p>
        <h1 className="mt-2 text-xl font-semibold">Admin</h1>
        <label className="mt-6 block text-[15px] font-medium" htmlFor="admin-key">
          Admin key
        </label>
        <input
          id="admin-key"
          type="password"
          autoComplete="current-password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          className="mt-1.5 w-full rounded-lg border border-ink/20 bg-floor px-3 py-2.5 text-[16px]"
          autoFocus
        />
        {err && (
          <p role="alert" className="mt-3 text-[15px] font-medium text-hold">
            {err}
          </p>
        )}
        <button disabled={busy || !key} className="mt-5 w-full rounded-lg bg-ink px-5 py-3 font-semibold text-paper disabled:opacity-40">
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        <p className="mt-4 text-[13px] leading-snug text-ink-soft">This page is only for the people who run KaamAI. Store owners use their own desk.</p>
      </form>
    </div>
  )
}

function useLoad<T>(url: string, onOut: () => void, version = 0): [T | null, string] {
  const [data, setData] = useState<T | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let live = true
    adminFetch<T>(url)
      .then((d) => live && (setData(d), setErr('')))
      .catch((x) => (x instanceof SignedOut ? onOut() : live && setErr((x as Error).message)))
    return () => {
      live = false
    }
  }, [url, onOut, version])
  return [data, err]
}

// ---------------------------------------------------------------- home: stats + stores

function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string }) {
  return (
    <div className="bg-paper px-4 py-4">
      <p className="text-[14px] text-ink-soft">{label}</p>
      <p className={`mt-1 font-stencil text-[40px] leading-none tabular-nums ${tone ?? ''}`}>{value}</p>
      {sub && <p className="mt-2 text-[13px] text-ink-soft">{sub}</p>}
    </div>
  )
}

function Home({ onOut }: { onOut: () => void }) {
  const [o, err1] = useLoad<Overview>('/api/admin/overview', onOut)
  const [stores, err2] = useLoad<StoreRow[]>('/api/admin/stores', onOut)
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<'all' | 'attention'>('all')
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase()
    return (stores ?? []).filter((s) => {
      if (filter === 'attention' && !(s.credits?.paused || s.credits?.low || s.pending > 0)) return false
      return !t || [s.name, s.code, s.city, s.owner].some((x) => x?.toLowerCase().includes(t))
    })
  }, [stores, q, filter])
  const err = err1 || err2
  if (err) return <p role="alert" className="text-hold">{err}</p>
  if (!o || !stores) return <p className="text-ink-soft">Loading…</p>
  const attention = stores.filter((s) => s.credits?.paused || s.credits?.low || s.pending > 0).length

  return (
    <div className="flex flex-col gap-10">
      <section aria-label="Totals">
        <h1 className="mb-4 text-2xl font-semibold">All stores</h1>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Stores" value={n(o.stores)} />
          <Stat
            label="People in stores"
            value={n(o.memberships.active)}
            sub={`${n(o.memberships.pending)} waiting to be let in · ${n(o.memberships.revoked)} removed`}
          />
          <Stat
            label="Signed in today"
            value={n(o.active.day)}
            sub={`${n(o.active.week)} this week · ${n(o.active.month)} in 30 days`}
          />
          <Stat label="Never signed in" value={n(o.never_signed_in)} sub="Added, but haven't used KaamAI yet" />
          <Stat label="AI credits used today" value={n(o.used.day.credits)} sub={`${n(o.used.day.times)} AI actions`} />
          <Stat label="Used this week" value={n(o.used.week.credits)} sub={`${n(o.used.week.times)} AI actions`} />
          <Stat label="Used in 30 days" value={n(o.used.month.credits)} sub={`${n(o.used.month.times)} AI actions`} />
          <Stat label="Credits added" value={n(o.granted)} sub="Top-ups and corrections, all time" tone="text-go" />
        </div>
      </section>

      <SignedInNow onOut={onOut} />

      <WebsiteVisits onOut={onOut} />

      <section aria-label="Credits used per day">
        <h2 className="mb-3 text-xl font-semibold">AI credits used, all stores, last 14 days</h2>
        <div className="bg-paper px-4 py-4">
          <div className="max-w-[820px]">
            <UsageChart usage={o.usage} />
          </div>
        </div>
      </section>

      <section aria-label="Stores">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h2 className="mr-auto text-xl font-semibold">Stores</h2>
          <div role="group" aria-label="Show" className="flex rounded-lg bg-paper p-1 text-[14px]">
            {(['all', 'attention'] as const).map((f) => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                aria-pressed={filter === f}
                className={`rounded-md px-3 py-1 font-semibold ${filter === f ? 'bg-ink text-paper' : ''}`}
              >
                {f === 'all' ? `All (${stores.length})` : `Need attention (${attention})`}
              </button>
            ))}
          </div>
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search name, code, city, owner"
            aria-label="Search stores"
            className="w-full rounded-lg border border-ink/20 bg-paper px-3 py-2 text-[15px] sm:w-72"
          />
        </div>
        <div className="overflow-x-auto bg-paper">
          <table className="w-full min-w-[860px] text-left text-[15px]">
            <thead className="border-b border-ink/15 text-[13px] text-ink-soft">
              <tr>
                <th className="px-4 py-2.5 font-medium">Store</th>
                <th className="px-3 py-2.5 font-medium">Owner</th>
                <th className="px-3 py-2.5 text-right font-medium">People</th>
                <th className="px-3 py-2.5 text-right font-medium">Active this week</th>
                <th className="px-3 py-2.5 font-medium">Last used</th>
                <th className="px-3 py-2.5 text-right font-medium">Credits left</th>
                <th className="px-3 py-2.5 text-right font-medium">Used, 30 days</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((s) => (
                <tr
                  key={s.id}
                  onClick={() => navigate(`/admin/store/${s.id}`)}
                  className="cursor-pointer border-b border-ink/10 last:border-0 hover:bg-floor/60"
                >
                  <td className="px-4 py-3">
                    <a
                      href={`/admin/store/${s.id}`}
                      onClick={(e) => {
                        e.preventDefault()
                        e.stopPropagation()
                        navigate(`/admin/store/${s.id}`)
                      }}
                      className="font-semibold underline-offset-2 hover:underline"
                    >
                      {s.name}
                    </a>
                    <span className="block text-[13px] text-ink-soft">
                      {s.code}
                      {s.city ? ` · ${s.city}` : ''} · since {date(s.created_at)}
                    </span>
                  </td>
                  <td className="px-3 py-3">{s.owner ?? <span className="text-ink-soft">No owner</span>}</td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    {n(s.people)}
                    {s.pending > 0 && <span className="block text-[13px] font-semibold text-hazard-deep">{s.pending} waiting</span>}
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">{n(s.active_week)}</td>
                  <td className="px-3 py-3 text-ink-soft">{ago(s.last_seen_at)}</td>
                  <td className="px-3 py-3 text-right">
                    <CreditsCell b={s.credits} />
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">{n(s.used_30d)}</td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-ink-soft">
                    No stores match.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

function CreditsCell({ b }: { b: Bal | null }) {
  if (!b) return <span className="text-ink-soft">Not started</span>
  return (
    <>
      <span className={`font-semibold tabular-nums ${b.paused ? 'text-hold' : ''}`}>{n(b.total)}</span>
      <span className={`block text-[13px] ${b.paused ? 'font-semibold text-hold' : b.low ? 'font-semibold text-hazard-deep' : 'text-ink-soft'}`}>
        {b.paused ? 'AI paused' : b.low ? 'Running low' : b.trial > 0 ? `Trial, ${b.trial_days_left} days left` : 'Paid credits'}
      </span>
    </>
  )
}

// ---------------------------------------------------------------- one store

const TIER: Record<string, string> = { owner: 'Owner', manager: 'Managers (have the desk)', floor: 'Floor staff' }
const STATUS: Record<string, string> = { pending: 'Waiting to be let in', revoked: 'Removed', rejected: 'Turned down' }
const KIND: Record<string, string> = { trial: 'Free trial started', topup: 'Credits added', expire: 'Free trial ended', adjust: 'Correction' }

function StoreView({ id, onOut }: { id: number; onOut: () => void }) {
  const [version, setVersion] = useState(0)
  const [d, err] = useLoad<StoreDetail>(`/api/admin/stores/${id}`, onOut, version)
  if (err) return <p role="alert" className="text-hold">{err}</p>
  if (!d) return <p className="text-ink-soft">Loading…</p>
  const s = d.store
  const b = d.credits.balance
  const tiers = (['owner', 'manager', 'floor'] as const).map((t) => [t, d.people.filter((p) => p.tier === t)] as const)

  return (
    <div className="flex flex-col gap-10">
      <div>
        <a
          href="/admin"
          onClick={(e) => {
            e.preventDefault()
            navigate('/admin')
          }}
          className="text-[15px] font-semibold text-ink-soft hover:text-ink"
        >
          ← All stores
        </a>
        <h1 className="mt-2 text-3xl font-semibold">{s.name}</h1>
        <p className="mt-1 text-[15px] text-ink-soft">
          Code <b className="text-ink">{s.code}</b>
          {s.city ? ` · ${s.city}` : ''} · started {date(s.created_at)}
          {s.created_by ? ` by ${s.created_by}` : ''}
          {s.phone ? ` · ${s.phone}` : ''}
          {s.gstin ? ` · GSTIN ${s.gstin}` : ''}
        </p>
      </div>

      <div className="grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="flex flex-col gap-10">
          <section aria-label="Credits">
            <h2 className="mb-3 text-xl font-semibold">AI credits</h2>
            <div className="bg-paper px-5 py-5">
              <p className="flex items-baseline gap-3">
                <span className={`font-stencil text-6xl leading-none tabular-nums ${b.paused ? 'text-hold' : ''}`}>{n(b.total)}</span>
                <span className="text-[16px] text-ink-soft">credits left</span>
              </p>
              <p className={`mt-3 text-[16px] font-semibold ${b.paused ? 'text-hold' : b.low ? 'text-hazard-deep' : 'text-go'}`}>
                {b.paused ? 'AI is paused for this store.' : b.low ? 'Running low.' : 'AI is on.'}
              </p>
              <dl className="mt-4 grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 border-t border-ink/10 pt-4 text-[15px]">
                <dt>
                  Free trial
                  <span className="block text-[13px] text-ink-soft">
                    {b.trial > 0 ? `${b.trial_days_left} days left` : 'Ended or used up'}
                  </span>
                </dt>
                <dd className="font-semibold tabular-nums">{n(b.trial)}</dd>
                <dt>Added credits</dt>
                <dd className="font-semibold tabular-nums">{n(b.paid)}</dd>
              </dl>
              <GiveCredits storeId={id} onDone={() => setVersion((v) => v + 1)} onOut={onOut} />
              <ExtendTrial storeId={id} hasTrial={b.trial > 0} onDone={() => setVersion((v) => v + 1)} onOut={onOut} />
            </div>
          </section>

          <section aria-label="Positions">
            <h2 className="mb-3 text-xl font-semibold">Positions</h2>
            <ul className="bg-paper px-5 py-2">
              {d.positions.map((p) => (
                <li key={p.id} className="border-b border-ink/10 py-2.5 last:border-0">
                  <div className="flex justify-between gap-3 text-[15px]">
                    <span className="font-semibold">{p.name}</span>
                    <span className="tabular-nums text-ink-soft">
                      {p.people} {p.people === 1 ? 'person' : 'people'}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[13px] text-ink-soft">
                    {p.tier === 'owner' ? 'Can do everything' : p.permissions.length ? p.permissions.join(', ').replaceAll('_', ' ') : 'No extra permissions'}
                    {Object.keys(p.limits).length > 0 &&
                      ` · limits: ${Object.entries(p.limits)
                        .map(([k, v]) => `${k.replaceAll('_', ' ')} Rs ${n(Number(v))}`)
                        .join(', ')}`}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        </div>

        <div className="flex flex-col gap-10">
          <section aria-label="Who works under whom">
            <h2 className="mb-1 text-xl font-semibold">Who works under whom</h2>
            <p className="mb-3 text-[14px] text-ink-soft">
              Grouped by position: the owner, then the managers who approve and run the team, then the floor. Credits are AI use in the last 30 days.
            </p>
            <div className="bg-paper px-5 py-3">
              {tiers.map(([t, people], i) =>
                people.length === 0 ? null : (
                  <div key={t} className={i > 0 ? 'ml-4 border-l-2 border-ink/15 pl-4' : ''} style={i === 2 ? { marginLeft: '2rem' } : undefined}>
                    <h3 className="pt-3 text-[13px] font-semibold text-ink-soft">{TIER[t]}</h3>
                    <ul>
                      {people.map((p) => (
                        <PersonRow key={p.membership_id} p={p} />
                      ))}
                    </ul>
                  </div>
                ),
              )}
              {d.unattributed_30d.credits > 0 && (
                <p className="border-t border-ink/10 py-3 text-[13px] text-ink-soft">
                  Plus {n(d.unattributed_30d.credits)} credits ({n(d.unattributed_30d.times)} actions) not tied to one person, such as reorder plans.
                </p>
              )}
            </div>
          </section>

          <section aria-label="Credits used">
            <h2 className="mb-3 text-xl font-semibold">Used in the last 14 days</h2>
            <div className="bg-paper px-4 py-4">
              <UsageChart usage={d.credits.usage} />
            </div>
          </section>

          <section aria-label="Credit history">
            <h2 className="mb-3 text-xl font-semibold">Credit history</h2>
            <ul className="max-h-[420px] overflow-y-auto bg-paper px-4 py-1">
              {d.credits.recent.map((e) => (
                <li key={e.id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 border-b border-ink/10 py-2 text-[15px] last:border-0">
                  <span className="truncate">
                    {e.kind === 'usage' ? (ACTION_LABEL[e.action ?? ''] ?? e.action) : (KIND[e.kind] ?? e.kind)}
                    {e.note && <span className="text-ink-soft">: {e.note}</span>}
                  </span>
                  <span className={`font-semibold tabular-nums ${e.delta > 0 ? 'text-go' : ''}`}>
                    {e.delta > 0 ? '+' : ''}
                    {n(e.delta)}
                  </span>
                  <span className="text-[13px] text-ink-soft">
                    {new Date(e.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
                  </span>
                  <span className="text-right text-[13px] tabular-nums text-ink-soft">{n(e.balance_after)} left</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  )
}

function PersonRow({ p }: { p: Person }) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 border-b border-ink/10 py-2.5 last:border-0">
      <div className="min-w-0">
        <p className="text-[15px]">
          <span className="font-semibold">{p.name}</span> <span className="text-ink-soft">· {p.position}</span>
          {p.status !== 'active' && (
            <span className={`ml-2 rounded px-1.5 py-0.5 text-[12px] font-semibold ${p.status === 'pending' ? 'bg-hazard text-on-hazard' : 'bg-ink/10'}`}>
              {STATUS[p.status] ?? p.status}
            </span>
          )}
        </p>
        <p className="truncate text-[13px] text-ink-soft">
          {[
            p.login_id && `Login ${p.login_id}`,
            p.email,
            p.phone,
            p.added_by ? `added by ${p.added_by} (${p.how})` : p.how,
            `last active ${ago(p.last_seen_at).toLowerCase()}`,
            p.last_sign_in && `signed in ${exactTime(p.last_sign_in.at)} on ${p.last_sign_in.device}`,
          ]
            .filter(Boolean)
            .join(' · ')}
        </p>
      </div>
      <div className="text-right">
        <p className="font-semibold tabular-nums">{n(p.credits_30d)}</p>
        <p className="text-[12px] text-ink-soft">{n(p.ai_actions_30d)} AI actions</p>
      </div>
    </li>
  )
}

function newId(): string {
  return crypto.randomUUID().replaceAll('-', '')
}

function GiveCredits({ storeId, onDone, onOut }: { storeId: number; onDone: () => void; onOut: () => void }) {
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [take, setTake] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  // One id per intended change: a double click or retry adds the credits once.
  const [rid, setRid] = useState(newId)
  const [sure, setSure] = useState(false)
  const value = Math.trunc(Number(amount))
  useEffect(() => setSure(false), [amount, take])
  const valid = Number.isFinite(value) && value > 0 && value <= 1_000_000

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!valid) return
    const credits = take ? -value : value
    if (!sure) {
      setSure(true) // a second press confirms
      return
    }
    setBusy(true)
    setMsg(null)
    try {
      const r = await adminFetch<{ done: boolean; balance: CreditBalance }>(`/api/admin/stores/${storeId}/credits`, {
        method: 'POST',
        body: JSON.stringify({ credits, note, request_id: rid }),
      })
      setSure(false)
      setMsg({ ok: true, text: r.done ? `Done. The store now has ${n(r.balance.total)} credits.` : 'Already done.' })
      setAmount('')
      setNote('')
      setRid(newId())
      onDone()
    } catch (x) {
      if (x instanceof SignedOut) onOut()
      else setMsg({ ok: false, text: (x as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="mt-5 border-t border-ink/10 pt-4">
      <h3 className="font-semibold">Change credits</h3>
      <div role="radiogroup" aria-label="Add or take away" className="mt-2 flex gap-2 text-[14px]">
        {[false, true].map((t) => (
          <button
            type="button"
            key={String(t)}
            role="radio"
            aria-checked={take === t}
            onClick={() => setTake(t)}
            className={`rounded-md px-3 py-1 font-semibold ${take === t ? 'bg-ink text-paper' : 'border border-ink/20'}`}
          >
            {t ? 'Take away' : 'Add'}
          </button>
        ))}
      </div>
      <div className="mt-3 grid grid-cols-[8rem_minmax(0,1fr)] gap-2">
        <input
          inputMode="numeric"
          value={amount}
          onChange={(e) => setAmount(e.target.value.replace(/[^0-9]/g, ''))}
          placeholder="Credits"
          aria-label="Credits"
          className="rounded-lg border border-ink/20 bg-floor px-3 py-2 text-[15px] tabular-nums"
        />
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={200}
          placeholder="Note, e.g. Paid by UPI, ref 1234"
          aria-label="Note"
          className="rounded-lg border border-ink/20 bg-floor px-3 py-2 text-[15px]"
        />
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        {[500, 1000, 5000].map((v) => (
          <button type="button" key={v} onClick={() => setAmount(String(v))} className="rounded-md border border-ink/20 px-2.5 py-1 text-[13px] font-semibold tabular-nums">
            {n(v)}
          </button>
        ))}
      </div>
      <button
        disabled={!valid || busy}
        className={`mt-3 w-full rounded-lg px-5 py-2.5 font-semibold disabled:opacity-40 ${take ? 'bg-hold text-paper' : 'bg-ink text-paper'}`}
      >
        {busy
          ? 'Saving…'
          : !valid
            ? take ? 'Take away credits' : 'Add credits'
            : sure
              ? `Yes, ${take ? 'take away' : 'add'} ${n(value)} credits`
              : `${take ? 'Take away' : 'Add'} ${n(value)} credits`}
      </button>
      {sure && !busy && (
        <p className="mt-2 text-[14px] text-ink-soft">
          Press again to confirm.{' '}
          <button type="button" onClick={() => setSure(false)} className="font-semibold underline">
            Cancel
          </button>
        </p>
      )}
      {msg && (
        <p role="status" className={`mt-2 text-[14px] font-medium ${msg.ok ? 'text-go' : 'text-hold'}`}>
          {msg.text}
        </p>
      )}
    </form>
  )
}

function ExtendTrial({ storeId, hasTrial, onDone, onOut }: { storeId: number; hasTrial: boolean; onDone: () => void; onOut: () => void }) {
  const [days, setDays] = useState(7)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [rid, setRid] = useState(newId)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setMsg(null)
    try {
      const r = await adminFetch<{ balance: CreditBalance }>(`/api/admin/stores/${storeId}/trial`, {
        method: 'POST',
        body: JSON.stringify({ days, request_id: rid }),
      })
      setMsg({ ok: true, text: `Done. ${r.balance.trial_days_left} days of free trial left.` })
      setRid(newId())
      onDone()
    } catch (x) {
      if (x instanceof SignedOut) onOut()
      else setMsg({ ok: false, text: (x as Error).message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={submit} className="mt-5 border-t border-ink/10 pt-4">
      <h3 className="font-semibold">Extend the free trial</h3>
      <p className="mt-0.5 text-[13px] text-ink-soft">
        {hasTrial ? 'Gives the unused trial credits more time.' : 'The trial has ended or been used up, so this only moves its end date. Add credits instead.'}
      </p>
      <div className="mt-2 flex gap-2">
        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          aria-label="Days"
          className="rounded-lg border border-ink/20 bg-floor px-3 py-2 text-[15px]"
        >
          {[3, 7, 14, 30].map((d) => (
            <option key={d} value={d}>
              {d} days
            </option>
          ))}
        </select>
        <button disabled={busy} className="flex-1 rounded-lg border border-ink/30 px-4 py-2 font-semibold disabled:opacity-40">
          {busy ? 'Saving…' : `Extend by ${days} days`}
        </button>
      </div>
      {msg && (
        <p role="status" className={`mt-2 text-[14px] font-medium ${msg.ok ? 'text-go' : 'text-hold'}`}>
          {msg.text}
        </p>
      )}
    </form>
  )
}

// ---------------------------------------------------------------- website visits

interface Visits {
  totals: Record<'day' | 'week' | 'month', { views: number; visitors: number }>
  days: { day: string; views: number; visitors: number }[]
  pages: { name: string; views: number; visitors: number }[]
  referrers: { name: string; views: number; visitors: number }[]
  devices: { phone: number; desktop: number }
  signed_in: { yes: number; no: number }
}

const PAGE_NAMES: Record<string, string> = {
  '/': 'Homepage',
  '/login': 'Sign in',
  '/start': 'Start a store',
  '/stores': 'Store picker',
  '/join/:code': 'Join a store (code or QR)',
  '/invite/:token': 'Invite link',
  '/other': 'Other links',
}

function pageName(p: string): string {
  if (PAGE_NAMES[p]) return PAGE_NAMES[p]
  const [area, page] = p.split('/').filter(Boolean)
  const where = area === 'manager' ? 'Desk' : area === 'employee' ? 'Floor' : area
  return page ? `${where}: ${page}` : where
}

function last14(): string[] {
  const out: string[] = []
  const now = new Date()
  for (let i = 13; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i)
    out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  }
  return out
}

function VisitsChart({ rows }: { rows: Visits['days'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const days = last14()
  const per = days.map((d) => rows.find((r) => r.day === d) ?? { day: d, views: 0, visitors: 0 })
  const W = 560
  const H = 140
  const padL = 30
  const padB = 20
  const step = Math.ceil(Math.max(3, ...per.map((p) => p.views)) / 3)
  const top = step * 3
  const slot = (W - padL) / days.length
  const bw = Math.min(26, slot * 0.62)
  const padT = 10 // room for the top axis label
  const y = (v: number) => padT + (H - padB - padT) * (1 - v / top)
  const label = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Website visits per day">
        {[0, step, step * 2, top].map((v) => (
          <g key={v}>
            <line x1={padL} x2={W} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity={0.1} />
            <text x={padL - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
              {v}
            </text>
          </g>
        ))}
        {per.map((p, i) => {
          const x = padL + i * slot + (slot - bw) / 2
          return (
            <g key={p.day} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={padL + i * slot} y={0} width={slot} height={H - padB} fill="transparent" />
              {p.views > 0 && (
                <rect x={x} y={y(p.views)} width={bw} height={H - padB - y(p.views)} rx={3} fill="var(--color-go)" opacity={hover == null || hover === i ? 1 : 0.45} />
              )}
              {(i % 3 === 0 || i === days.length - 1) && (
                <text x={x + bw / 2} y={H - 5} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
                  {i === days.length - 1 ? 'Today' : label(p.day)}
                </text>
              )}
            </g>
          )
        })}
      </svg>
      {hover != null && (
        <div
          className="pointer-events-none absolute top-0 rounded-md bg-ink px-3 py-2 text-[13px] text-paper shadow-lg"
          style={{ left: `${((padL + hover * slot + slot / 2) / W) * 100}%`, transform: 'translateX(-50%)' }}
        >
          <b>{hover === days.length - 1 ? 'Today' : label(per[hover].day)}</b>
          <div>{n(per[hover].views)} visits</div>
          <div>{n(per[hover].visitors)} visitors</div>
        </div>
      )}
      <table className="sr-only">
        <caption>Website visits per day</caption>
        <tbody>
          {per.map((p) => (
            <tr key={p.day}>
              <th>{p.day}</th>
              <td>{p.views} visits</td>
              <td>{p.visitors} visitors</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function TopList({ title, rows, name, empty }: { title: string; rows: Visits['pages']; name: (s: string) => string; empty: string }) {
  const max = Math.max(1, ...rows.map((r) => r.views))
  return (
    <div className="bg-paper px-4 py-4">
      <h3 className="mb-3 font-semibold">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-[14px] text-ink-soft">{empty}</p>
      ) : (
        <ul className="flex flex-col gap-2.5">
          {rows.map((r) => (
            <li key={r.name} className="text-[14px]">
              <div className="flex gap-3">
                <span className="mr-auto truncate">{name(r.name)}</span>
                <span className="tabular-nums">{n(r.views)}</span>
                <span className="w-24 text-right tabular-nums text-ink-soft">{n(r.visitors)} {r.visitors === 1 ? 'person' : 'people'}</span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-floor">
                <div className="h-1.5 rounded-full bg-go" style={{ width: `${(r.views / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const people = (k: number) => `${n(k)} ${k === 1 ? 'visitor' : 'visitors'}`

function WebsiteVisits({ onOut }: { onOut: () => void }) {
  const [v, err] = useLoad<Visits>('/api/admin/visits', onOut)
  return (
    <section aria-label="Website visits">
      <h2 className="mb-1 text-xl font-semibold">Website visits</h2>
      <p className="mb-3 text-[14px] text-ink-soft">
        Pages opened on the site. A visitor counts once a day; no cookies and no IP addresses are kept. Your admin visits aren't counted.
      </p>
      {err ? (
        <p role="alert" className="text-hold">{err}</p>
      ) : !v ? (
        <p className="text-ink-soft">Loading…</p>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Visits today" value={n(v.totals.day.views)} sub={people(v.totals.day.visitors)} />
            <Stat label="Visits this week" value={n(v.totals.week.views)} sub={`${people(v.totals.week.visitors)}, counted per day`} />
            <Stat label="Visits in 30 days" value={n(v.totals.month.views)} sub={`${people(v.totals.month.visitors)}, counted per day`} />
            <Stat
              label="On a phone"
              value={`${Math.round((v.devices.phone / Math.max(1, v.devices.phone + v.devices.desktop)) * 100)}%`}
              sub={`${n(v.signed_in.yes)} of ${n(v.signed_in.yes + v.signed_in.no)} visits were signed in, 30 days`}
            />
          </div>
          <div className="bg-paper px-4 py-4">
            <h3 className="mb-2 font-semibold">Visits per day, last 14 days</h3>
            <div className="max-w-[820px]">
              <VisitsChart rows={v.days} />
            </div>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <TopList title="Top pages, 30 days" rows={v.pages} name={pageName} empty="No visits yet." />
            <TopList title="Came from, 30 days" rows={v.referrers} name={(s) => s.replace(/^www\./, '')} empty="No visits from other sites yet." />
          </div>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- who is signed in

interface SignedInPerson {
  employee_id: number
  name: string
  email: string | null
  phone: string | null
  last_seen_at: string
  stores: { id: number; name: string; code: string; position: string; tier: string; last_seen_at: string }[]
  sign_ins: { at: string; device: string; how: string; store: string | null }[]
}

/** A button that asks once more before it acts (no browser pop-ups). */
function ConfirmButton({ label, confirm, busyLabel, onConfirm, danger }: {
  label: string; confirm: string; busyLabel: string; onConfirm: () => Promise<void>; danger?: boolean
}) {
  const [armed, setArmed] = useState(false)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!armed) return
    const t = setTimeout(() => setArmed(false), 5000)
    return () => clearTimeout(t)
  }, [armed])
  const click = async () => {
    if (!armed) return setArmed(true)
    setBusy(true)
    try {
      await onConfirm()
    } finally {
      setBusy(false)
      setArmed(false)
    }
  }
  const tone = armed ? 'border-hold bg-hold text-paper' : danger ? 'border-hold/50 text-hold' : 'border-ink/20'
  return (
    <button onClick={click} disabled={busy} className={`whitespace-nowrap rounded-lg border px-3 py-1.5 text-[14px] font-semibold disabled:opacity-50 ${tone}`}>
      {busy ? busyLabel : armed ? confirm : label}
    </button>
  )
}

function SignedInNow({ onOut }: { onOut: () => void }) {
  const [version, setVersion] = useState(0)
  const [rows, err] = useLoad<SignedInPerson[]>('/api/admin/signed-in', onOut, version)
  const [note, setNote] = useState('')
  const [q, setQ] = useState('')
  const act = async (url: string, body: unknown, done: string) => {
    setNote('')
    try {
      await adminFetch(url, { method: 'POST', body: JSON.stringify(body) })
      setNote(done)
      setVersion((v) => v + 1)
    } catch (x) {
      if (x instanceof SignedOut) onOut()
      else setNote((x as Error).message)
    }
  }
  const t = q.trim().toLowerCase()
  const shown = (rows ?? []).filter((p) => !t || [p.name, p.email, p.phone, ...p.stores.map((s) => `${s.name} ${s.code}`)].some((x) => x?.toLowerCase().includes(t)))
  return (
    <section aria-label="Signed in now">
      <div className="mb-1 flex flex-wrap items-center gap-3">
        <h2 className="mr-auto text-xl font-semibold">
          Signed in now{rows ? ` (${rows.length})` : ''}
        </h2>
        {rows && rows.length > 0 && (
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search name, store"
            aria-label="Search signed-in people"
            className="w-full rounded-lg border border-ink/20 bg-paper px-3 py-2 text-[15px] sm:w-60"
          />
        )}
        <ConfirmButton
          label="Sign out everyone"
          confirm="Press again: sign out all"
          busyLabel="Signing out…"
          danger
          onConfirm={() => act('/api/admin/sign-out-everyone', { confirm: 'everyone' }, 'Everyone was signed out. They can sign in again.')}
        />
      </div>
      <p className="mb-3 text-[14px] text-ink-soft">
        People who used KaamAI in the last 12 hours (one shift). Signing someone out ends their sign-in on every phone and computer; they can sign in again.
      </p>
      {note && (
        <p role="status" className="mb-3 text-[15px] font-medium">
          {note}
        </p>
      )}
      {err ? (
        <p role="alert" className="text-hold">{err}</p>
      ) : !rows ? (
        <p className="text-ink-soft">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="bg-paper px-4 py-5 text-ink-soft">Nobody is signed in right now.</p>
      ) : (
        <div className="overflow-x-auto bg-paper">
          <table className="w-full min-w-[820px] text-left text-[15px]">
            <thead className="border-b border-ink/15 text-[13px] text-ink-soft">
              <tr>
                <th className="px-4 py-2.5 font-medium">Person</th>
                <th className="px-3 py-2.5 font-medium">Store and position</th>
                <th className="px-3 py-2.5 font-medium">Signed in at, on</th>
                <th className="px-3 py-2.5 font-medium">Last active</th>
                <th className="px-4 py-2.5 text-right font-medium">
                  <span className="sr-only">Sign out</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.employee_id} className="border-b border-ink/10 last:border-0">
                  <td className="px-4 py-3">
                    <span className="font-semibold">{p.name}</span>
                    {(p.email || p.phone) && <span className="block text-[13px] text-ink-soft">{p.email ?? p.phone}</span>}
                  </td>
                  <td className="px-3 py-3">
                    {p.stores.map((s) => (
                      <a
                        key={s.id}
                        href={`/admin/store/${s.id}`}
                        onClick={(e) => {
                          e.preventDefault()
                          navigate(`/admin/store/${s.id}`)
                        }}
                        className="block underline-offset-2 hover:underline"
                      >
                        {s.name} <span className="text-ink-soft">· {s.position}</span>
                      </a>
                    ))}
                  </td>
                  <td className="px-3 py-3">
                    {p.sign_ins.length === 0 ? (
                      <span className="text-[14px] text-ink-soft">Before sign-ins were recorded</span>
                    ) : (
                      p.sign_ins.map((s) => (
                        <span key={s.at + s.device} className="block text-[14px] leading-snug [&:not(:first-child)]:mt-1.5">
                          <span className="tabular-nums">{exactTime(s.at)}</span>
                          <span className="block text-[13px] text-ink-soft">
                            {s.device} · {s.how}
                          </span>
                        </span>
                      ))
                    )}
                  </td>
                  <td className="px-3 py-3 text-ink-soft">{ago(p.last_seen_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <ConfirmButton
                      label="Sign out"
                      confirm={`Sign out ${p.name.split(' ')[0]}?`}
                      busyLabel="Signing out…"
                      onConfirm={() => act(`/api/admin/people/${p.employee_id}/sign-out`, {}, `${p.name} was signed out.`)}
                    />
                  </td>
                </tr>
              ))}
              {shown.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-ink-soft">
                    Nobody matches.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
