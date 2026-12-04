// New people who signed up with Firebase and are waiting for the manager to let them in.
import { useEffect, useState } from 'react'
import { apiFetch } from './auth'
import { LANGUAGES } from './Login'
import { getJSON } from './screen'

interface Signup {
  id: number
  name: string
  email: string
  language: string
  at: string
}

const langLabel = (v: string) => LANGUAGES.find((l) => l.value === v)?.label ?? v

/** Shown on the desk only while someone is waiting. `version` bumps on every live event. */
export function SignupRequests({ version }: { version: number }) {
  const [rows, setRows] = useState<Signup[]>([])
  const [roles, setRoles] = useState<Record<number, 'employee' | 'manager'>>({})
  const [busy, setBusy] = useState<number | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  useEffect(() => {
    getJSON<Signup[]>('/api/signups').then(setRows).catch(() => {})
  }, [version])

  if (rows.length === 0) return null

  async function decide(s: Signup, approve: boolean) {
    setBusy(s.id)
    setProblem(null)
    const r = await apiFetch(`/api/signups/${s.id}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approve, role: roles[s.id] ?? 'employee' }),
    })
    setBusy(null)
    if (!r.ok) return setProblem((await r.json().catch(() => ({}))).detail ?? 'That did not go through. Try again.')
    setRows((prev) => prev.filter((x) => x.id !== s.id))
  }

  return (
    <section aria-label="New people asking to join">
      <h2 className="mb-3 flex items-baseline gap-3 text-xl font-semibold">
        New people asking to join
        <span className="rounded-full bg-hazard px-2.5 text-[15px] font-semibold text-ink tabular-nums">{rows.length}</span>
      </h2>
      {problem && <p role="alert" className="mb-3 border-l-4 border-hold bg-paper px-4 py-3 text-[15px]">{problem}</p>}
      <ul className="flex flex-col gap-3">
        {rows.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-x-5 gap-y-3 rounded-sm bg-paper px-5 py-4 shadow-[0_2px_0_rgb(28_36_51/0.08)]">
            <div className="min-w-0 flex-1">
              <p className="text-[18px] font-semibold">{s.name}</p>
              <p className="truncate text-[15px] text-ink-soft">
                {s.email}, speaks {langLabel(s.language)}, asked {new Date(s.at).toLocaleString([], { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
              </p>
            </div>
            <label className="flex items-center gap-2 text-[15px]">
              Joins as
              <select
                value={roles[s.id] ?? 'employee'}
                onChange={(e) => setRoles((r) => ({ ...r, [s.id]: e.target.value as 'employee' | 'manager' }))}
                className="rounded-md border-2 border-ink/15 bg-paper px-2 py-1.5 font-semibold"
              >
                <option value="employee">Floor worker</option>
                <option value="manager">Manager</option>
              </select>
            </label>
            <div className="flex gap-2">
              <button
                disabled={busy === s.id}
                onClick={() => void decide(s, false)}
                className="rounded-lg border-2 border-ink/15 px-4 py-2 font-semibold hover:border-hold disabled:opacity-50"
              >
                Turn down
              </button>
              <button
                disabled={busy === s.id}
                onClick={() => void decide(s, true)}
                className="rounded-lg bg-go px-4 py-2 font-semibold text-paper disabled:opacity-50"
              >
                Let in
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
