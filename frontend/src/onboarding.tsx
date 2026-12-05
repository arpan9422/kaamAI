// Getting into a store: start your own, join with a code (or the QR poster), open an
// invite link, wait to be let in, or pick which store to work in today.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { apiFetch, useAuth, type StorePlace } from './auth'
import Login, { Field, Frame, inputCls, LanguagePicker, linkCls, primaryCls, Problem } from './Login'
import { navigate } from './router'

const ghostCls =
  'rounded-lg border-2 border-ink/15 py-3 text-[17px] font-semibold hover:border-ink focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50'

function useBusy() {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  async function run(action: () => Promise<void>) {
    setBusy(true)
    setProblem(null)
    try {
      await action()
    } catch (err) {
      setProblem((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return { busy, problem, run }
}

function SignOut() {
  const { logout } = useAuth()
  return (
    <button className={`${linkCls} self-start`} onClick={() => void logout().then(() => navigate('/login', true))}>
      Sign out
    </button>
  )
}

/** A store code box that goes to /join/CODE. */
function CodeEntry({ autoFocus = false }: { autoFocus?: boolean }) {
  const [code, setCode] = useState('')
  return (
    <form
      className="flex gap-2"
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        if (code.length >= 4) navigate(`/join/${code}`)
      }}
    >
      <label className="sr-only" htmlFor="join-code">Store code</label>
      <input
        id="join-code"
        className={`${inputCls} min-w-0 font-semibold tracking-[0.2em] uppercase`}
        value={code}
        onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 8))}
        placeholder="PUNE7K"
        autoCapitalize="characters"
        autoFocus={autoFocus}
      />
      <button disabled={code.length < 4} className="shrink-0 rounded-lg bg-ink px-5 text-[17px] font-semibold text-paper disabled:opacity-40">
        Join
      </button>
    </form>
  )
}

function storeLine(s: { name: string; city: string | null }) {
  return s.city ? `${s.name}, ${s.city}` : s.name
}

// ---------------------------------------------------------------- the gate

/** Signed in, but not working in a store yet: start one, join one, wait, or choose. */
export function AccountGate() {
  const { status, account } = useAuth()
  if (status === 'pending') return <Waiting />
  if (status === 'choose-store') return <StorePicker />
  const removed = account?.stores.filter((s) => s.status === 'revoked' || s.status === 'rejected') ?? []

  if (account?.pinSession) {
    return (
      <Frame lead="This floor login no longer works." below={<SignOut />}>
        <p className="text-[17px]">Your access to {removed[0] ? storeLine(removed[0]) : 'this store'} was removed. Ask your manager.</p>
      </Frame>
    )
  }
  return (
    <Frame lead={`Signed in as ${account?.email || account?.name}. Where do you work?`} below={<SignOut />}>
      {removed.length > 0 && (
        <p className="border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">
          Your access to {removed.map(storeLine).join(' and ')} was removed by the owner.
        </p>
      )}
      <div className="flex flex-col gap-2">
        <p className="text-[17px] font-semibold">I work at a store that uses KaamAI</p>
        <p className="text-[15px] text-ink-soft">Type the code from the poster at the dock, or scan its QR with your camera.</p>
        <CodeEntry autoFocus />
      </div>
      <div className="flex items-center gap-3 text-[14px] text-ink-soft" aria-hidden>
        <span className="h-px flex-1 bg-ink/15" />
        or
        <span className="h-px flex-1 bg-ink/15" />
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-[17px] font-semibold">I own or run the store</p>
        <button className={primaryCls} onClick={() => navigate('/start')}>Start my store</button>
      </div>
    </Frame>
  )
}

function Waiting() {
  const { account, refresh } = useAuth()
  const { busy, run } = useBusy()
  const waiting = account?.stores.filter((s) => s.status === 'pending') ?? []

  // Check now and then, so being let in opens the app by itself.
  useEffect(() => {
    const t = setInterval(() => void refresh().catch(() => {}), 15000)
    return () => clearInterval(t)
  }, [refresh])

  return (
    <Frame lead="Request sent. A manager at the store lets you in." below={<SignOut />}>
      <div className="flex items-center gap-3">
        <span className="waiting inline-block h-3 w-3 rounded-full bg-hazard" aria-hidden />
        <p className="text-[17px] font-semibold">Waiting to join {waiting.map(storeLine).join(' and ')}</p>
      </div>
      <p className="text-[16px] text-ink-soft">
        {account?.name ? `${account.name.split(' ')[0]}, ` : ''}this page opens the app by itself once you're let in. You can close it and come back later.
      </p>
      <button disabled={busy} onClick={() => void run(refresh)} className={ghostCls}>
        {busy ? 'Checking…' : 'Check again'}
      </button>
    </Frame>
  )
}

/** In more than one store: pick today's. Also the "Add or join a store" page. */
export function StorePicker({ adding = false }: { adding?: boolean }) {
  const { account, switchStore, user } = useAuth()
  const { busy, problem, run } = useBusy()
  const stores = account?.stores ?? []
  const open = (s: StorePlace) => run(async () => {
    await switchStore(s.store_id)
    navigate('/', true)
  })
  return (
    <Frame
      lead={adding ? 'Join another store, or start your own.' : 'You work at more than one store. Which one today?'}
      below={
        <div className="flex flex-col gap-2">
          {user && <button className={`${linkCls} self-start`} onClick={() => history.back()}>Back to {user.store_name}</button>}
          <SignOut />
        </div>
      }
    >
      {!adding && (
        <ul className="flex flex-col gap-2">
          {stores.map((s) => (
            <li key={s.store_id}>
              <button
                disabled={busy || s.status !== 'active'}
                onClick={() => void open(s)}
                className="flex w-full items-center justify-between gap-3 rounded-lg border-2 border-ink/15 px-4 py-3 text-left hover:border-ink disabled:cursor-default disabled:hover:border-ink/15"
              >
                <span>
                  <span className="block text-[18px] font-semibold">{s.name}</span>
                  <span className="block text-[15px] text-ink-soft">
                    {s.city ? `${s.city}, ` : ''}
                    {s.status === 'active' ? s.position : s.status === 'pending' ? 'waiting to be let in' : 'access removed'}
                  </span>
                </span>
                {s.status === 'active' && <span aria-hidden className="text-[22px]">›</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      <Problem text={problem} />
      <div className="flex flex-col gap-2">
        <p className="text-[16px] font-semibold">Join with a store code</p>
        <CodeEntry autoFocus={adding} />
      </div>
      <button className={ghostCls} onClick={() => navigate('/start')}>Start a new store</button>
    </Frame>
  )
}

// ---------------------------------------------------------------- start a store

const STEPS = ['Your store', 'Language', 'Stock'] as const

function Steps({ at }: { at: number }) {
  return (
    <ol className="flex gap-2 text-[14px]" aria-label="Setup steps">
      {STEPS.map((label, i) => (
        <li
          key={label}
          aria-current={i === at ? 'step' : undefined}
          className={`flex-1 border-t-4 pt-1.5 ${i < at ? 'border-go text-ink-soft' : i === at ? 'border-ink font-semibold' : 'border-ink/15 text-ink-soft'}`}
        >
          {i + 1}. {label}
        </li>
      ))}
    </ol>
  )
}

/** /start: an owner sets up their store in three short steps. */
export function StartStore() {
  const { status, account, startStore } = useAuth()
  const [step, setStep] = useState(0)
  const [storeName, setStoreName] = useState('')
  const [city, setCity] = useState('')
  const [yourName, setYourName] = useState(account?.name ?? '')
  const [language, setLanguage] = useState('hinglish')
  const [made, setMade] = useState<{ store_id: number; code: string } | null>(null)
  const { busy, problem, run } = useBusy()

  useEffect(() => {
    if (account?.name && !yourName) setYourName(account.name)
  }, [account?.name, yourName])

  if (status === 'signed-out') {
    return <Login accountOnly lead="Start your store on KaamAI. First, sign in or make an account. It's free." />
  }
  if (account?.pinSession) {
    return (
      <Frame lead="Starting a store needs an email or Google account." below={<SignOut />}>
        <p className="text-[17px]">Sign out of this floor login, then sign in with Google or email.</p>
      </Frame>
    )
  }

  if (step === 0) {
    return (
      <Frame lead="Set up your store. It takes a minute." below={<button className={linkCls} onClick={() => history.back()}>Back</button>}>
        <Steps at={0} />
        <form className="contents" onSubmit={(e: FormEvent) => (e.preventDefault(), setStep(1))}>
          <Field label="Store or business name">
            <input className={inputCls} value={storeName} onChange={(e) => setStoreName(e.target.value)} placeholder="Mehta Traders" required minLength={2} autoFocus autoComplete="organization" />
          </Field>
          <Field label="City">
            <input className={inputCls} value={city} onChange={(e) => setCity(e.target.value)} placeholder="Pune" required minLength={2} autoComplete="address-level2" />
          </Field>
          <Field label="Your name">
            <input className={inputCls} value={yourName} onChange={(e) => setYourName(e.target.value)} required minLength={2} autoComplete="name" />
          </Field>
          <button className={primaryCls}>Next</button>
        </form>
      </Frame>
    )
  }

  if (step === 1) {
    return (
      <Frame lead={`What do people speak on the floor at ${storeName}?`} below={<button className={linkCls} onClick={() => setStep(0)}>Back</button>}>
        <Steps at={1} />
        <LanguagePicker value={language} onChange={setLanguage} />
        <p className="text-[15px] text-ink-soft">KaamAI answers each person in the language they speak to it. This is the starting language for you; your team picks theirs when they join.</p>
        <Problem text={problem} />
        <button
          disabled={busy}
          className={primaryCls}
          onClick={() => void run(async () => {
            setMade(await startStore({ store_name: storeName.trim(), city: city.trim(), your_name: yourName.trim(), language }))
            setStep(2)
          })}
        >
          {busy ? 'Setting up…' : `Create ${storeName}`}
        </button>
      </Frame>
    )
  }

  return (
    <Frame lead={`${storeName} is ready. Your store code is ${made?.code}.`}>
      <Steps at={2} />
      <p className="text-[17px]">Add what you sell. You can change any of it later.</p>
      <Problem text={problem} />
      <button
        disabled={busy}
        className={primaryCls}
        onClick={() => void run(async () => {
          const r = await apiFetch('/api/store/sample-catalogue', { method: 'POST' })
          if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? 'Could not add the catalogue.')
          navigate('/manager/team?welcome=1', true)
        })}
      >
        {busy ? 'Adding…' : 'Start from a sample catalogue'}
      </button>
      <p className="-mt-2 text-[14px] text-ink-soft">24 everyday items (rice, atta, oil, biscuits…) with Hindi and Marathi names, prices, and zero stock.</p>
      <button className={ghostCls} onClick={() => navigate('/manager/import', true)}>
        Photograph your stock register
      </button>
      <p className="-mt-2 text-[14px] text-ink-soft">KaamAI reads the handwritten pages; you check each item before it's saved.</p>
      <button className={ghostCls} onClick={() => navigate('/manager/team?welcome=1', true)}>
        Skip: I'll add stock from a supplier bill
      </button>
    </Frame>
  )
}

// ---------------------------------------------------------------- join by code / QR

/** /join/:code: the QR poster and the code both land here. */
export function JoinPage({ code }: { code: string }) {
  const { status, account, joinStore, switchStore } = useAuth()
  const [store, setStore] = useState<{ id: number; name: string; city: string | null; code: string } | null | 'missing'>(null)
  const [name, setName] = useState(account?.name ?? '')
  const [language, setLanguage] = useState('hinglish')
  const { busy, problem, run } = useBusy()

  useEffect(() => {
    fetch(`/api/join/${encodeURIComponent(code)}`)
      .then((r) => (r.ok ? r.json() : 'missing'))
      .then(setStore)
      .catch(() => setStore('missing'))
  }, [code])
  useEffect(() => {
    if (account?.name && !name) setName(account.name)
  }, [account?.name, name])

  if (store === null) return <Frame lead="Looking up the store…"><span /></Frame>
  if (store === 'missing') {
    return (
      <Frame lead={`No store has the code ${code.toUpperCase()}.`} below={<button className={linkCls} onClick={() => navigate('/')}>Go back</button>}>
        <p className="text-[17px]">Check the code on the poster, or ask your manager for it.</p>
        <CodeEntry autoFocus />
      </Frame>
    )
  }
  const where = storeLine(store)
  if (status === 'signed-out') return <Login accountOnly lead={`Join ${where} on KaamAI. Sign in with Google or email first.`} />
  const mine = account?.stores.find((s) => s.store_id === store.id)
  if (mine?.status === 'active') {
    return (
      <Frame lead={`You're already part of ${where}.`}>
        <button className={primaryCls} disabled={busy} onClick={() => void run(async () => {
          await switchStore(mine.store_id)
          navigate('/', true)
        })}>
          Open {store.name}
        </button>
      </Frame>
    )
  }

  if (account?.pinSession) {
    return (
      <Frame lead={`Joining ${where} needs an email or Google account.`} below={<SignOut />}>
        <p className="text-[17px]">You're on a shared floor login. Sign out, then sign in with your own account.</p>
      </Frame>
    )
  }

  return (
    <Frame lead={`Join ${where}`} below={<SignOut />}>
      <form
        className="contents"
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          void run(async () => {
            await joinStore(store.code, name.trim(), language)
            navigate('/', true)
          })
        }}
      >
        <Field label="Your name, as your manager knows you">
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoComplete="name" autoFocus={!name} />
        </Field>
        <LanguagePicker value={language} onChange={setLanguage} />
        <Problem text={problem} />
        <button disabled={busy} className={primaryCls}>{busy ? 'Sending…' : 'Ask to join'}</button>
        <p className="text-[15px] text-ink-soft">A manager at {store.name} lets you in. You'll get in by yourself once they do.</p>
      </form>
    </Frame>
  )
}

// ---------------------------------------------------------------- invite link

/** /invite/:token: someone was invited by name; they're in as soon as they accept. */
export function InvitePage({ token }: { token: string }) {
  const { status, account, acceptInvite } = useAuth()
  const [invite, setInvite] = useState<{ store_name: string; city: string | null; name: string; position: string } | null | 'gone'>(null)
  const [language, setLanguage] = useState('hinglish')
  const { busy, problem, run } = useBusy()

  useEffect(() => {
    fetch(`/api/invites/open/${encodeURIComponent(token)}`)
      .then((r) => (r.ok ? r.json() : 'gone'))
      .then(setInvite)
      .catch(() => setInvite('gone'))
  }, [token])

  if (invite === null) return <Frame lead="Opening your invite…"><span /></Frame>
  if (invite === 'gone') {
    return (
      <Frame lead="This invite link has been used or has expired." below={<button className={linkCls} onClick={() => navigate('/')}>Go to KaamAI</button>}>
        <p className="text-[17px]">Ask the person who sent it for a new one, or join with the store code.</p>
        <CodeEntry />
      </Frame>
    )
  }
  const where = storeLine({ name: invite.store_name, city: invite.city })
  const intro: ReactNode = (
    <>
      {invite.name.split(' ')[0]}, you're invited to {where} as <strong>{invite.position}</strong>.
    </>
  )
  if (status === 'signed-out') {
    return <Login accountOnly lead={`${invite.name.split(' ')[0]}, you're invited to ${where} as ${invite.position}. Sign in with Google or email to accept.`} />
  }
  return (
    <Frame lead={`Welcome to ${invite.store_name}`} below={<SignOut />}>
      <p className="text-[17px]">{intro}</p>
      {account?.email && <p className="text-[15px] text-ink-soft">Joining as {account.email}</p>}
      <LanguagePicker value={language} onChange={setLanguage} />
      <Problem text={problem} />
      <button
        disabled={busy}
        className={primaryCls}
        onClick={() => void run(async () => {
          await acceptInvite(token, language)
          navigate('/', true)
        })}
      >
        {busy ? 'Joining…' : `Join ${invite.store_name}`}
      </button>
    </Frame>
  )
}
