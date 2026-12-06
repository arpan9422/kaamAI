// AI credits: what the store has left, what used it, and (later) buying more.
import { useEffect, useState } from 'react'
import { getJSON } from './screen'
import { Link } from './router'

export interface CreditBalance {
  trial: number
  paid: number
  total: number
  trial_expires_at: string | null
  trial_days_left: number
  paused: boolean
  low: boolean
}

interface CreditsInfo {
  balance: CreditBalance
  prices: Record<string, number>
  grace: number
  low_at: number
  usage: { day: string; action: string; credits: number; times: number }[]
  recent: { id: number; at: string; kind: string; action: string | null; delta: number; balance_after: number; note: string | null }[]
  can_buy: boolean
  buy_note: string
}

export const ACTION_LABEL: Record<string, string> = {
  voice_turn: 'Voice reply',
  camera_count: 'Camera count',
  damage_photo: 'Damage photo',
  bill_scan: 'Bill reading',
  register_page: 'Register page read',
  reorder_plan: 'Reorder plan by Gemini',
}
const KIND_LABEL: Record<string, string> = {
  trial: 'Free trial started',
  topup: 'Credits added',
  expire: 'Free trial ended',
  adjust: 'Correction',
}

const n = (v: number) => v.toLocaleString('en-IN')

/** A strip across the top of the desk when AI is paused, credits are low, or the trial ends soon. */
export function CreditsBanner({ b }: { b: CreditBalance | null }) {
  if (!b) return null
  const trialEnding = b.trial > 0 && b.trial_days_left <= 3 && b.paid < 50
  if (!b.paused && !b.low && !trialEnding) return null
  const text = b.paused
    ? 'AI is paused: the store has used up its credits. Voice, camera and photo reading are off until you recharge. Work by hand still saves.'
    : b.low
      ? `Only ${n(b.total)} AI credits left. When they run out, voice and camera stop until you recharge.`
      : `The free trial ends in ${b.trial_days_left} ${b.trial_days_left === 1 ? 'day' : 'days'}. Its ${n(b.trial)} unused credits go with it.`
  return (
    <div role="status" className={`mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 text-[15px] ${b.paused ? 'bg-hold text-paper' : 'bg-hazard text-on-hazard'}`}>
      <span className="min-w-0 flex-1 font-medium">{text}</span>
      <Link to="/manager/credits" className={`shrink-0 rounded-lg px-4 py-1.5 font-semibold ${b.paused ? 'bg-paper text-ink' : 'bg-ink text-paper'}`}>
        See credits
      </Link>
    </div>
  )
}

export function CreditsPage({ version }: { version: number }) {
  const [info, setInfo] = useState<CreditsInfo | null>(null)
  useEffect(() => {
    getJSON<CreditsInfo>('/api/credits').then(setInfo)
  }, [version])
  if (!info) return null
  const b = info.balance

  return (
    <div className="mt-2 grid gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <div className="flex flex-col gap-10">
        <section aria-label="Credits left">
          <h2 className="mb-3 text-xl font-semibold">AI credits</h2>
          <div className="bg-paper px-5 py-5">
            <p className="flex items-baseline gap-3">
              <span className={`font-stencil text-6xl leading-none tabular-nums ${b.paused ? 'text-hold' : ''}`}>{n(b.total)}</span>
              <span className="text-[16px] text-ink-soft">credits left</span>
            </p>
            <p className={`mt-3 text-[16px] font-semibold ${b.paused ? 'text-hold' : b.low ? 'text-hazard-deep' : 'text-go'}`}>
              {b.paused ? 'AI is paused until you recharge.' : b.low ? 'Running low.' : 'AI is on.'}
            </p>
            <dl className="mt-4 grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 border-t border-ink/10 pt-4 text-[15px]">
              <dt>
                Free trial
                <span className="block text-[13px] text-ink-soft">
                  {b.trial > 0
                    ? `${b.trial_days_left} ${b.trial_days_left === 1 ? 'day' : 'days'} left, then unused trial credits end`
                    : 'Ended or used up'}
                </span>
              </dt>
              <dd className="font-semibold tabular-nums">{n(b.trial)}</dd>
              <dt>
                Added credits
                <span className="block text-[13px] text-ink-soft">Never expire</span>
              </dt>
              <dd className="font-semibold tabular-nums">{n(b.paid)}</dd>
            </dl>
            <div className="mt-5">
              <button disabled className="w-full rounded-lg bg-ink px-5 py-3 font-semibold text-paper disabled:opacity-40">
                Recharge
              </button>
              <p className="mt-2 text-[14px] text-ink-soft">{info.buy_note}</p>
            </div>
          </div>
        </section>

        <section aria-label="What uses credits">
          <h2 className="mb-3 text-xl font-semibold">What uses credits</h2>
          <ul className="bg-paper px-5 py-2">
            {Object.entries(info.prices).map(([action, price]) => (
              <li key={action} className="flex justify-between border-b border-ink/10 py-2 text-[15px] last:border-0">
                <span>{ACTION_LABEL[action] ?? action}</span>
                <span className="font-semibold tabular-nums">
                  {price} {price === 1 ? 'credit' : 'credits'}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[14px] leading-snug text-ink-soft">
            Only AI work uses credits. Taps, typing, approvals and every desk page are free. A failed reading is not charged. When
            credits run out, the store can go {Math.abs(info.grace)} below zero so nobody is cut off mid-dispatch; then AI pauses.
          </p>
        </section>
      </div>

      <div className="flex flex-col gap-10">
        <section aria-label="Credits used">
          <h2 className="mb-3 text-xl font-semibold">Used in the last 14 days</h2>
          <div className="bg-paper px-4 py-4">
            <UsageChart usage={info.usage} />
            <ByAction usage={info.usage} />
          </div>
        </section>
        <section aria-label="Recent changes">
          <h2 className="mb-3 text-xl font-semibold">Recent</h2>
          {info.recent.length === 0 ? (
            <p className="text-[15px] text-ink-soft">Nothing yet.</p>
          ) : (
            <ul className="max-h-[420px] overflow-y-auto bg-paper px-4 py-1">
              {info.recent.map((e) => (
                <li key={e.id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 border-b border-ink/10 py-2 text-[15px] last:border-0">
                  <span className="truncate">
                    {e.kind === 'usage' ? ACTION_LABEL[e.action ?? ''] ?? e.action : KIND_LABEL[e.kind] ?? e.kind}
                    {e.note && <span className="text-ink-soft">: {e.note}</span>}
                  </span>
                  <span className={`font-semibold tabular-nums ${e.delta < 0 ? '' : 'text-go'}`}>
                    {e.delta > 0 ? '+' : ''}
                    {n(e.delta)}
                  </span>
                  <span className="text-[13px] text-ink-soft">
                    {new Date(e.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
                  </span>
                  <span className="text-right text-[13px] text-ink-soft tabular-nums">{n(e.balance_after)} left</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}

function days14(): string[] {
  const out: string[] = []
  const now = new Date()
  for (let i = 13; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i)
    out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  }
  return out
}

export function UsageChart({ usage }: { usage: CreditsInfo['usage'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const days = days14()
  const per = days.map((d) => usage.filter((u) => u.day === d).reduce((s, u) => s + u.credits, 0))
  const W = 560
  const H = 140
  const padL = 30
  const padB = 20
  const step = Math.ceil(Math.max(3, ...per) / 3)
  const top = step * 3
  const slot = (W - padL) / days.length
  const bw = Math.min(26, slot * 0.62)
  const y = (v: number) => (H - padB) * (1 - v / top)
  const label = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Credits used per day">
        {[0, step, step * 2, top].map((v) => (
          <g key={v}>
            <line x1={padL} x2={W} y1={y(v)} y2={y(v)} stroke="rgb(28 36 51 / 0.1)" />
            <text x={padL - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
              {v}
            </text>
          </g>
        ))}
        {per.map((v, i) => {
          const x = padL + i * slot + (slot - bw) / 2
          return (
            <g key={days[i]} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={padL + i * slot} y={0} width={slot} height={H - padB} fill="transparent" />
              {v > 0 && (
                <rect x={x} y={y(v)} width={bw} height={H - padB - y(v)} rx={3} fill="var(--color-stamp)" opacity={hover == null || hover === i ? 1 : 0.45} />
              )}
              {(i % 3 === 0 || i === days.length - 1) && (
                <text x={x + bw / 2} y={H - 5} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
                  {i === days.length - 1 ? 'Today' : label(days[i])}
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
          <b>{hover === days.length - 1 ? 'Today' : label(days[hover])}</b>
          <div>{n(per[hover])} credits</div>
        </div>
      )}
      <table className="sr-only">
        <caption>Credits used per day</caption>
        <tbody>
          {days.map((d, i) => (
            <tr key={d}>
              <th>{d}</th>
              <td>{per[i]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ByAction({ usage }: { usage: CreditsInfo['usage'] }) {
  const totals: Record<string, { credits: number; times: number }> = {}
  for (const u of usage) {
    const t = (totals[u.action] ??= { credits: 0, times: 0 })
    t.credits += u.credits
    t.times += u.times
  }
  const rows = Object.entries(totals).sort((a, b) => b[1].credits - a[1].credits)
  if (!rows.length) return <p className="mt-4 text-[14px] text-ink-soft">No AI work yet in these 14 days.</p>
  const max = Math.max(1, ...rows.map(([, t]) => t.credits))
  return (
    <ul className="mt-5 flex flex-col gap-1.5">
      {rows.map(([action, t]) => (
        <li key={action} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 text-[14px]">
          <span className="truncate">
            {ACTION_LABEL[action] ?? action} <span className="text-ink-soft">× {n(t.times)}</span>
          </span>
          <span className="tabular-nums">{n(t.credits)}</span>
          <span className="col-span-2 h-1.5 overflow-hidden rounded-full bg-ink/10" aria-hidden>
            <span className="block h-full rounded-full bg-ink/70" style={{ width: `${(t.credits / max) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  )
}
