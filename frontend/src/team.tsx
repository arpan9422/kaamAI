// The team: who works here and in what position, people asking to join, invite links,
// and the positions editor (what each position may do, and its rupee limits).
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { apiFetch, useAuth } from './auth'
import { LANGUAGES } from './Login'
import { Link } from './router'

interface Person {
  membership_id: number
  employee_id: number
  name: string
  email: string | null
  language: string
  status: 'pending' | 'active' | 'revoked' | 'rejected'
  position_id: number
  position: string
  is_owner: boolean
  login_id: string | null
  has_pin: boolean
  requested_at: string
  joined_at: string | null
  last_seen_at: string | null
  is_me: boolean
}
interface Position {
  id: number
  name: string
  permissions: string[]
  limits: Record<string, number>
  is_owner: boolean
  built_in: boolean
  members: number
  summary: string[]
}
interface Catalogue {
  positions: Position[]
  catalogue: { key: string; group: string; label: string; help: string }[]
  owner_only: string[]
  limits: { key: string; label: string }[]
  templates: { name: string; permissions: string[]; limits: Record<string, number> }[]
}
interface Invite {
  id: number
  name: string
  contact: string | null
  position: string
  expires_at: string
}

const card = 'rounded-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08)]'
const btnPrimary = 'rounded-lg bg-ink px-4 py-2 font-semibold text-paper disabled:opacity-50 focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard'
const btnGhost = 'rounded-lg border-2 border-ink/15 px-4 py-2 font-semibold hover:border-ink disabled:opacity-50'
const input = 'w-full rounded-md border-2 border-ink/15 bg-paper px-3 py-2 text-[16px] outline-none focus:border-ink'
const langLabel = (v: string) => LANGUAGES.find((l) => l.value === v)?.label ?? v
const inr = (n: number) => `₹${n.toLocaleString('en-IN')}`

async function send(url: string, method: string, body?: unknown): Promise<Record<string, unknown>> {
  const r = await apiFetch(url, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That did not go through. Try again.')
  return data
}

function ago(iso: string | null): string {
  if (!iso) return 'not yet'
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 2) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const h = Math.round(mins / 60)
  if (h < 24) return `${h} h ago`
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="border-l-4 border-hold bg-paper px-4 py-2.5 text-[15px]">{text}</p> : null
}

/** One sentence on what a position can do, for the editor and the people list. */
export function positionSentence(name: string, perms: string[], limits: Record<string, number | string>, cat: Catalogue | null): string {
  if (!cat) return ''
  const label = (k: string) => cat.catalogue.find((c) => c.key === k)?.label.toLowerCase() ?? k
  const can = cat.catalogue.filter((c) => perms.includes(c.key)).map((c) => c.label.toLowerCase())
  const parts: string[] = []
  if (can.length) parts.push(`can ${can.slice(0, 4).join(', ')}${can.length > 4 ? ` and ${can.length - 4} more` : ''}`)
  const cap = Number(limits.approve_up_to)
  if (perms.includes('approve')) parts.push(cap ? `approve up to ${inr(cap)}` : 'approve any amount')
  const cant = ['see_costs', 'see_money', 'approve'].filter((k) => !perms.includes(k)).map(label)
  if (cant.length) parts.push(`can't ${cant.join(' or ')}`)
  const article = /^[aeiou]/i.test(name) ? 'An' : 'A'
  return parts.length ? `${article} ${name || 'new position'} ${parts.join(', ')}.` : `${article} ${name || 'new position'} can't do anything yet.`
}

// ---------------------------------------------------------------- join requests (also on the overview)

export function JoinRequests({ version, positions: given }: { version: number; positions?: Position[] }) {
  const [people, setPeople] = useState<Person[]>([])
  const [positions, setPositions] = useState<Position[]>(given ?? [])
  const [chosen, setChosen] = useState<Record<number, number>>({})
  const [busy, setBusy] = useState<number | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const { user } = useAuth()

  useEffect(() => {
    apiFetch('/api/team').then((r) => (r.ok ? r.json() : [])).then((rows: Person[]) => setPeople(rows.filter((p) => p.status === 'pending')))
    if (!given) apiFetch('/api/positions').then((r) => (r.ok ? r.json() : { positions: [] })).then((c: Catalogue) => setPositions(c.positions))
  }, [version, given])
  useEffect(() => {
    if (given) setPositions(given)
  }, [given])

  if (people.length === 0) return null
  const floor = positions.find((p) => p.name === 'Floor worker') ?? positions.find((p) => !p.is_owner)
  const choices = positions.filter((p) => user?.is_owner || !p.is_owner)

  async function decide(p: Person, approve: boolean) {
    setBusy(p.membership_id)
    setProblem(null)
    try {
      await send(`/api/team/${p.membership_id}`, 'POST', approve ? { action: 'approve', position_id: chosen[p.membership_id] ?? floor?.id } : { action: 'reject' })
      setPeople((prev) => prev.filter((x) => x.membership_id !== p.membership_id))
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <section aria-label="People asking to join">
      <h2 className="mb-3 flex items-baseline gap-3 text-xl font-semibold">
        Asking to join
        <span className="rounded-full bg-hazard px-2.5 text-[15px] font-semibold text-on-hazard tabular-nums">{people.length}</span>
      </h2>
      <Problem text={problem} />
      <ul className="mt-2 flex flex-col gap-3">
        {people.map((p) => (
          <li key={p.membership_id} className={`${card} flex flex-wrap items-center gap-x-5 gap-y-3 px-5 py-4`}>
            <div className="min-w-0 flex-1">
              <p className="text-[18px] font-semibold">{p.name}</p>
              <p className="truncate text-[15px] text-ink-soft">
                {p.email ? `${p.email}, ` : ''}speaks {langLabel(p.language)}, asked {ago(p.requested_at)}
              </p>
            </div>
            <label className="flex items-center gap-2 text-[15px]">
              Joins as
              <select
                value={chosen[p.membership_id] ?? floor?.id ?? ''}
                onChange={(e) => setChosen((c) => ({ ...c, [p.membership_id]: Number(e.target.value) }))}
                className="rounded-md border-2 border-ink/15 bg-paper px-2 py-1.5 font-semibold"
              >
                {choices.map((pos) => <option key={pos.id} value={pos.id}>{pos.name}</option>)}
              </select>
            </label>
            <div className="flex gap-2">
              <button disabled={busy === p.membership_id} onClick={() => void decide(p, false)} className={`${btnGhost} hover:border-hold`}>
                Turn down
              </button>
              <button disabled={busy === p.membership_id} onClick={() => void decide(p, true)} className="rounded-lg bg-go px-4 py-2 font-semibold text-paper disabled:opacity-50">
                Let in
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

// ---------------------------------------------------------------- the page

type Tab = 'people' | 'positions' | 'invite'

export function TeamPage({ version }: { version: number }) {
  const { user, can } = useAuth()
  const params = new URLSearchParams(location.search)
  const [tab, setTab] = useState<Tab>(params.get('welcome') ? 'invite' : 'people')
  const [people, setPeople] = useState<Person[]>([])
  const [cat, setCat] = useState<Catalogue | null>(null)
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    apiFetch('/api/team').then((r) => (r.ok ? r.json() : [])).then(setPeople)
    apiFetch('/api/positions').then((r) => (r.ok ? r.json() : null)).then(setCat)
  }, [version, tick])

  const tabs: [Tab, string][] = [
    ['people', `People (${people.filter((p) => p.status === 'active').length})`],
    ['positions', 'Positions'],
    ['invite', 'Invite people'],
  ]

  return (
    <div className="mt-2 flex flex-col gap-8">
      {params.get('welcome') && (
        <div className="border-l-4 border-go bg-paper px-5 py-4">
          <p className="text-[19px] font-semibold">{user?.store_name} is set up.</p>
          <p className="mt-1 text-[16px] text-ink-soft">
            Bring your team in. Put the QR poster up at the dock, or send someone a personal invite on WhatsApp.
          </p>
        </div>
      )}
      <div role="tablist" aria-label="Team" className="flex gap-1 border-b-2 border-ink/10">
        {tabs.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`-mb-0.5 border-b-[3px] px-3 py-2 text-[16px] font-semibold ${tab === key ? 'border-ink' : 'border-transparent text-ink-soft hover:text-ink'}`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'people' && (
        <>
          <JoinRequests version={version + tick} positions={cat?.positions} />
          <People people={people} cat={cat} onChange={reload} />
        </>
      )}
      {tab === 'positions' && cat && <Positions cat={cat} editable={can('manage_positions')} onChange={reload} />}
      {tab === 'invite' && cat && <InvitePeople positions={cat.positions} />}
    </div>
  )
}

// ---------------------------------------------------------------- people

function People({ people, cat, onChange }: { people: Person[]; cat: Catalogue | null; onChange: () => void }) {
  const { user } = useAuth()
  const [confirm, setConfirm] = useState<number | null>(null)
  const [pinFor, setPinFor] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const listed = people.filter((p) => p.status !== 'pending' && p.status !== 'rejected')
  const choices = (cat?.positions ?? []).filter((p) => user?.is_owner || !p.is_owner)

  async function act(p: Person, body: Record<string, unknown>) {
    setBusy(true)
    setProblem(null)
    try {
      await send(`/api/team/${p.membership_id}`, 'POST', body)
      setConfirm(null)
      onChange()
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-label="People">
      <Problem text={problem} />
      <ul className="mt-2 flex flex-col divide-y divide-ink/10 bg-paper">
        {listed.map((p) => {
          const locked = p.is_me || (p.is_owner && !user?.is_owner)
          const gone = p.status === 'revoked'
          return (
            <li key={p.membership_id} className={`px-5 py-4 ${gone ? 'bg-floor/60' : ''}`}>
              <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                <div className="min-w-[12rem] flex-1">
                  <p className={`text-[18px] font-semibold ${gone ? 'text-ink-soft line-through decoration-hold/60' : ''}`}>
                    {p.name}
                    {p.is_me && <span className="ml-2 text-[14px] font-normal text-ink-soft">(you)</span>}
                  </p>
                  <p className="text-[14px] text-ink-soft">
                    {langLabel(p.language)}
                    {gone ? ', access removed' : `, last active ${ago(p.last_seen_at)}`}
                    {p.login_id ? `, floor login "${p.login_id}"` : ''}
                  </p>
                </div>
                {locked || gone ? (
                  <span className={`rounded px-2 py-1 text-[14px] font-semibold ${p.is_owner ? 'bg-stamp text-paper' : 'bg-floor'}`}>{p.position}</span>
                ) : (
                  <label className="text-[15px]">
                    <span className="sr-only">Position of {p.name}</span>
                    <select
                      value={p.position_id}
                      disabled={busy}
                      onChange={(e) => void act(p, { action: 'set_position', position_id: Number(e.target.value) })}
                      className="rounded-md border-2 border-ink/15 bg-paper px-2 py-1.5 font-semibold"
                    >
                      {choices.map((pos) => <option key={pos.id} value={pos.id}>{pos.name}</option>)}
                    </select>
                  </label>
                )}
                <div className="flex gap-2">
                  {!gone && (!p.is_owner || user?.is_owner || p.is_me) && (
                    <button className={`${btnGhost} px-3 py-1.5 text-[14px]`} onClick={() => setPinFor(pinFor === p.membership_id ? null : p.membership_id)}>
                      {p.has_pin ? 'Change PIN' : 'Set floor PIN'}
                    </button>
                  )}
                  {!locked && !gone && (
                    <button className="rounded-lg border-2 border-hold/50 px-3 py-1.5 text-[14px] font-semibold text-hold hover:border-hold" onClick={() => setConfirm(p.membership_id)}>
                      Remove access
                    </button>
                  )}
                  {!locked && gone && (
                    <button disabled={busy} className={`${btnGhost} px-3 py-1.5 text-[14px]`} onClick={() => void act(p, { action: 'restore' })}>
                      Give access back
                    </button>
                  )}
                </div>
              </div>
              {confirm === p.membership_id && (
                <div role="alertdialog" aria-label={`Remove ${p.name}'s access`} className="mt-3 flex flex-wrap items-center gap-3 border-l-4 border-hold bg-floor px-4 py-3">
                  <p className="flex-1 text-[15px]">
                    Take away {p.name.split(' ')[0]}'s access to {user?.store_name}? They're signed out right away, even mid-call. You can give it back later.
                  </p>
                  <button className={btnGhost} onClick={() => setConfirm(null)}>Keep</button>
                  <button disabled={busy} className="rounded-lg bg-hold px-4 py-2 font-semibold text-paper disabled:opacity-50" onClick={() => void act(p, { action: 'revoke' })}>
                    Remove access
                  </button>
                </div>
              )}
              {pinFor === p.membership_id && <PinForm person={p} onDone={() => (setPinFor(null), onChange())} />}
            </li>
          )
        })}
      </ul>
      <p className="mt-3 text-[14px] text-ink-soft">
        A floor PIN lets someone sign in on a shared phone with the store code, their login ID and PIN, no email needed.
      </p>
    </section>
  )
}

function PinForm({ person, onDone }: { person: Person; onDone: () => void }) {
  const [loginId, setLoginId] = useState(person.login_id ?? person.name.split(' ')[0].toLowerCase())
  const [pin, setPin] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  return (
    <form
      className="mt-3 flex flex-wrap items-end gap-3 bg-floor px-4 py-3"
      onSubmit={async (e: FormEvent) => {
        e.preventDefault()
        try {
          await send(`/api/team/${person.membership_id}/pin`, 'POST', { login_id: loginId, pin })
          onDone()
        } catch (err) {
          setProblem((err as Error).message)
        }
      }}
    >
      <label className="flex flex-col gap-1 text-[14px] font-semibold">
        Login ID
        <input className={`${input} w-40`} value={loginId} onChange={(e) => setLoginId(e.target.value.replace(/[^A-Za-z0-9._-]/g, ''))} required minLength={2} />
      </label>
      <label className="flex flex-col gap-1 text-[14px] font-semibold">
        New PIN (4 to 6 digits)
        <input className={`${input} w-36 tracking-[0.4em]`} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 6))} inputMode="numeric" type="password" autoComplete="new-password" required minLength={4} />
      </label>
      <button className={btnPrimary}>Save PIN</button>
      {problem && <p role="alert" className="w-full text-[14px] text-hold">{problem}</p>}
    </form>
  )
}

// ---------------------------------------------------------------- invites

function InvitePeople({ positions }: { positions: Position[] }) {
  const { user } = useAuth()
  const choices = positions.filter((p) => user?.is_owner || !p.is_owner)
  const floor = choices.find((p) => p.name === 'Floor worker') ?? choices[0]
  const [name, setName] = useState('')
  const [contact, setContact] = useState('')
  const [positionId, setPositionId] = useState<number | undefined>(floor?.id)
  const [made, setMade] = useState<{ link: string; name: string; position: string; contact: string } | null>(null)
  const [open, setOpen] = useState<Invite[]>([])
  const [problem, setProblem] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    apiFetch('/api/invites').then((r) => (r.ok ? r.json() : [])).then(setOpen)
  }, [tick])
  useEffect(() => {
    if (positionId === undefined && floor) setPositionId(floor.id)
  }, [floor, positionId])

  const message = made
    ? `Namaste ${made.name.split(' ')[0]}! ${user?.name.split(' ')[0]} invited you to ${user?.store_name} on KaamAI as ${made.position}. Open this link to join: ${made.link}`
    : ''
  const phone = made?.contact.replace(/\D/g, '') ?? ''
  const whatsapp = `https://wa.me/${phone.length >= 10 ? (phone.length === 10 ? `91${phone}` : phone) : ''}?text=${encodeURIComponent(message)}`

  return (
    <div className="grid gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
      <section aria-label="Invite someone" className="flex flex-col gap-4">
        <div>
          <h2 className="text-xl font-semibold">Invite someone by name</h2>
          <p className="mt-1 text-[15px] text-ink-soft">They open the link, sign in with Google or email, and they're in, with the position you choose. Links work once, for 7 days.</p>
        </div>
        {!made ? (
          <form
            className={`${card} flex flex-col gap-4 px-5 py-5`}
            onSubmit={async (e: FormEvent) => {
              e.preventDefault()
              setProblem(null)
              try {
                const r = await send('/api/invites', 'POST', { name: name.trim(), contact: contact.trim(), position_id: positionId })
                setMade({ link: `${location.origin}${r.path}`, name: name.trim(), position: String(r.position), contact: contact.trim() })
                setTick((t) => t + 1)
              } catch (err) {
                setProblem((err as Error).message)
              }
            }}
          >
            <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
              Name
              <input className={input} value={name} onChange={(e) => setName(e.target.value)} required minLength={2} placeholder="Ramesh Yadav" />
            </label>
            <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
              WhatsApp number or email <span className="font-normal text-ink-soft">(optional, to send it)</span>
              <input className={input} value={contact} onChange={(e) => setContact(e.target.value)} placeholder="98765 43210" inputMode="email" />
            </label>
            <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
              Position
              <select className={input} value={positionId ?? ''} onChange={(e) => setPositionId(Number(e.target.value))}>
                {choices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <Problem text={problem} />
            <button className={`${btnPrimary} py-3 text-[17px]`}>Make invite link</button>
          </form>
        ) : (
          <div className={`${card} flex flex-col gap-4 px-5 py-5`}>
            <p className="text-[17px]">
              Invite for <strong>{made.name}</strong> as <strong>{made.position}</strong> is ready.
            </p>
            <p className="break-all rounded-md bg-floor px-3 py-2 font-mono text-[14px]">{made.link}</p>
            <div className="flex flex-wrap gap-2">
              <a href={whatsapp} target="_blank" rel="noreferrer" className="rounded-lg bg-go px-4 py-2.5 font-semibold text-paper">
                Share on WhatsApp
              </a>
              <button
                className={btnGhost}
                onClick={() => void navigator.clipboard.writeText(message).then(() => setCopied(true))}
              >
                {copied ? 'Copied' : 'Copy message'}
              </button>
              {made.contact.includes('@') && (
                <a className={btnGhost} href={`mailto:${made.contact}?subject=${encodeURIComponent(`Join ${user?.store_name} on KaamAI`)}&body=${encodeURIComponent(message)}`}>
                  Email it
                </a>
              )}
            </div>
            <button className="self-start text-[15px] font-semibold underline underline-offset-4" onClick={() => (setMade(null), setName(''), setContact(''), setCopied(false))}>
              Invite someone else
            </button>
          </div>
        )}

        {open.length > 0 && (
          <div>
            <h3 className="mb-2 text-[17px] font-semibold">Links not used yet</h3>
            <ul className="flex flex-col divide-y divide-ink/10 bg-paper px-4">
              {open.map((i) => (
                <li key={i.id} className="flex items-center justify-between gap-3 py-2.5 text-[15px]">
                  <span>
                    <span className="font-semibold">{i.name}</span>, {i.position}
                    <span className="text-ink-soft"> (until {new Date(i.expires_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })})</span>
                  </span>
                  <button className="text-[14px] font-semibold text-hold" onClick={() => void send(`/api/invites/${i.id}`, 'DELETE').then(() => setTick((t) => t + 1))}>
                    Cancel
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section aria-label="Everyone at once" className="flex flex-col gap-3">
        <h2 className="text-xl font-semibold">Or let anyone ask to join</h2>
        <p className="text-[15px] text-ink-soft">
          Put the store's QR poster up at the dock. People scan it with their phone camera, sign in, and ask to join. You let them in from the People tab.
        </p>
        <Link to="/manager/store" className={`${btnPrimary} self-start py-3 text-[17px]`}>
          Get the QR poster and store code
        </Link>
      </section>
    </div>
  )
}

// ---------------------------------------------------------------- positions

function Positions({ cat, editable, onChange }: { cat: Catalogue; editable: boolean; onChange: () => void }) {
  const [editing, setEditing] = useState<Position | 'new' | null>(null)
  const groups = useMemo(() => [...new Set(cat.catalogue.map((c) => c.group))], [cat])

  if (editing) {
    return <PositionEditor cat={cat} groups={groups} position={editing === 'new' ? null : editing} onClose={() => (setEditing(null), onChange())} />
  }
  return (
    <section aria-label="Positions" className="flex flex-col gap-4">
      <p className="max-w-2xl text-[15px] text-ink-soft">
        A position is what someone may do here, and up to how many rupees before a manager has to approve.
        {editable ? '' : ' Only the owner changes positions.'}
      </p>
      <ul className="grid gap-4 md:grid-cols-2">
        {cat.positions.map((p) => (
          <li key={p.id} className={`${card} flex flex-col gap-2 px-5 py-4`}>
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-[19px] font-semibold">{p.name}</h3>
              <span className="text-[14px] text-ink-soft">{p.members} {p.members === 1 ? 'person' : 'people'}</span>
            </div>
            <p className="text-[15px] leading-snug">
              {p.is_owner ? 'Everything, including positions and store settings. A store always keeps at least one owner.' : positionSentence(p.name, p.permissions, p.limits, cat)}
            </p>
            {Object.keys(p.limits).length > 0 && (
              <p className="text-[14px] text-ink-soft">
                {cat.limits.filter((l) => p.limits[l.key] !== undefined).map((l) => `${l.label}: ${inr(p.limits[l.key])}`).join('; ')}
              </p>
            )}
            {editable && !p.is_owner && (
              <button className="mt-1 self-start text-[15px] font-semibold underline underline-offset-4" onClick={() => setEditing(p)}>
                Edit
              </button>
            )}
          </li>
        ))}
      </ul>
      {editable && (
        <div className="flex flex-wrap items-center gap-2">
          <button className={btnPrimary} onClick={() => setEditing('new')}>New position</button>
          {cat.templates
            .filter((t) => !cat.positions.some((p) => p.name.toLowerCase() === t.name.toLowerCase()))
            .map((t) => (
              <button
                key={t.name}
                className={btnGhost}
                onClick={() => void send('/api/positions', 'POST', t).then(onChange)}
              >
                + {t.name}
              </button>
            ))}
        </div>
      )}
    </section>
  )
}

function PositionEditor({ cat, groups, position, onClose }: { cat: Catalogue; groups: string[]; position: Position | null; onClose: () => void }) {
  const { user } = useAuth()
  const [name, setName] = useState(position?.name ?? '')
  const [perms, setPerms] = useState<string[]>(position?.permissions ?? ['dispatch', 'deliver'])
  const [limits, setLimits] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(position?.limits ?? {}).map(([k, v]) => [k, String(v)])),
  )
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const toggle = (k: string) => setPerms((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]))
  const numeric = Object.fromEntries(Object.entries(limits).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)]))

  async function save(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setProblem(null)
    try {
      const body = { name: name.trim(), permissions: perms, limits: numeric }
      if (position) await send(`/api/positions/${position.id}`, 'PATCH', body)
      else await send('/api/positions', 'POST', body)
      onClose()
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!position) return
    setBusy(true)
    try {
      await send(`/api/positions/${position.id}`, 'DELETE')
      onClose()
    } catch (err) {
      setProblem((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={save} className="flex max-w-3xl flex-col gap-6">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-xl font-semibold">{position ? `Edit ${position.name}` : 'New position'}</h2>
        <button type="button" className="text-[15px] font-semibold underline underline-offset-4" onClick={onClose}>Back to positions</button>
      </div>
      <label className="flex max-w-sm flex-col gap-1.5 text-[15px] font-semibold">
        Name
        <input className={input} value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={60} placeholder="Supervisor" autoFocus={!position} />
      </label>

      <p aria-live="polite" className="sticky top-[76px] z-10 border-l-4 border-stamp bg-paper px-4 py-3 text-[17px] leading-snug shadow-[0_2px_0_rgb(28_36_51/0.08)]">
        {positionSentence(name.trim(), perms, numeric, cat)}
      </p>

      {groups.map((g) => (
        <fieldset key={g} className="flex flex-col gap-2">
          <legend className="mb-1 text-[17px] font-semibold">{g}</legend>
          {cat.catalogue.filter((c) => c.group === g).map((c) => {
            const ownerOnly = cat.owner_only.includes(c.key) && !user?.is_owner
            return (
              <label key={c.key} className={`flex cursor-pointer items-start gap-3 rounded-md px-3 py-2 hover:bg-paper ${ownerOnly ? 'opacity-50' : ''}`}>
                <input type="checkbox" className="mt-1 size-5 accent-ink" checked={perms.includes(c.key)} disabled={ownerOnly} onChange={() => toggle(c.key)} />
                <span>
                  <span className="block text-[16px] font-semibold">{c.label}</span>
                  <span className="block text-[14px] text-ink-soft">{c.help}</span>
                </span>
              </label>
            )
          })}
        </fieldset>
      ))}

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-[17px] font-semibold">Limits</legend>
        <p className="-mt-1 text-[14px] text-ink-soft">Leave empty to use the store's limit. Above a limit, the action waits for someone who can approve it.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {cat.limits.map((l) => (
            <label key={l.key} className={`flex flex-col gap-1 text-[14px] font-semibold ${l.key === 'approve_up_to' && !perms.includes('approve') ? 'opacity-50' : ''}`}>
              {l.label}
              <span className="flex items-center rounded-md border-2 border-ink/15 bg-paper focus-within:border-ink">
                <span className="pl-3 text-ink-soft" aria-hidden>₹</span>
                <input
                  className="w-full bg-transparent px-2 py-2 text-[16px] outline-none"
                  inputMode="numeric"
                  value={limits[l.key] ?? ''}
                  placeholder="store limit"
                  disabled={l.key === 'approve_up_to' && !perms.includes('approve')}
                  onChange={(e) => setLimits((x) => ({ ...x, [l.key]: e.target.value.replace(/\D/g, '') }))}
                />
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <Problem text={problem} />
      <div className="flex flex-wrap items-center gap-3">
        <button disabled={busy} className={`${btnPrimary} px-6 py-3 text-[17px]`}>{position ? 'Save position' : 'Create position'}</button>
        <button type="button" className={btnGhost} onClick={onClose}>Cancel</button>
        {position && !position.built_in && (
          <button type="button" disabled={busy} className="ml-auto text-[15px] font-semibold text-hold" onClick={() => void remove()}>
            Delete position
          </button>
        )}
      </div>
    </form>
  )
}

export type { Catalogue, Position as PositionRow }
