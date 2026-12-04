import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useAuth } from './auth'

const inputCls = 'w-full rounded-lg border-2 border-ink/15 bg-paper px-4 py-3 text-[18px] outline-none focus:border-ink'
const primaryCls =
  'mt-1 rounded-lg bg-ink py-3.5 text-[18px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50'
const linkCls = 'font-semibold text-ink underline decoration-ink/30 underline-offset-4 hover:decoration-ink'

export const LANGUAGES = [
  { value: 'hinglish', label: 'Hinglish' },
  { value: 'hindi', label: 'हिंदी' },
  { value: 'marathi', label: 'मराठी' },
  { value: 'english', label: 'English' },
]

type View = 'sign-in' | 'sign-up' | 'pin' | 'reset'

/** Page frame: hazard tape, the KaamAI mark, a line under it, then a ticket-style card. */
function Frame(props: { lead: string; children: ReactNode; below?: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <div className="hazard-tape h-1.5" aria-hidden />
      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-sm">
          <h1 className="font-stencil text-[56px] leading-none tracking-wide">KaamAI</h1>
          <p className="mt-2 text-[17px] text-ink-soft">{props.lead}</p>
          <div className="mt-8 overflow-hidden rounded-b-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]">
            <div className="perforated h-2.5" aria-hidden />
            <div className="flex flex-col gap-4 px-5 pt-3 pb-6">{props.children}</div>
          </div>
          {props.below && <div className="mt-4 text-[15px] text-ink-soft">{props.below}</div>}
        </div>
      </main>
    </div>
  )
}

function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">
      {text}
    </p>
  ) : null
}

function Field(props: { label: string; children: ReactNode }) {
  return <label className="flex flex-col gap-1.5 text-[15px] font-semibold">{props.label}{props.children}</label>
}

function LanguagePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-semibold">Language you speak at work</legend>
      <div className="grid grid-cols-2 gap-2">
        {LANGUAGES.map((l) => (
          <label
            key={l.value}
            className={`cursor-pointer rounded-lg border-2 px-3 py-2.5 text-center text-[17px] has-[:focus-visible]:outline-4 has-[:focus-visible]:outline-hazard ${
              value === l.value ? 'border-ink bg-ink text-paper' : 'border-ink/15'
            }`}
          >
            <input type="radio" name="language" value={l.value} checked={value === l.value} onChange={() => onChange(l.value)} className="sr-only" />
            {l.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function GoogleButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      className="flex items-center justify-center gap-3 rounded-lg border-2 border-ink/15 bg-paper py-3 text-[17px] font-semibold hover:border-ink focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50"
    >
      <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden>
        <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
        <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
        <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
        <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
      </svg>
      Continue with Google
    </button>
  )
}

function Or() {
  return (
    <div className="flex items-center gap-3 text-[14px] text-ink-soft" aria-hidden>
      <span className="h-px flex-1 bg-ink/15" />
      or
      <span className="h-px flex-1 bg-ink/15" />
    </div>
  )
}

export default function Login() {
  const auth = useAuth()
  const firebaseOn = auth.mode !== 'simple'
  const pinOn = auth.mode !== 'firebase'
  const [view, setView] = useState<View>(firebaseOn ? 'sign-in' : 'pin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [secret, setSecret] = useState('')
  const [language, setLanguage] = useState('hinglish')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  useEffect(() => setView(firebaseOn ? 'sign-in' : 'pin'), [firebaseOn])

  function go(v: View) {
    setView(v)
    setProblem(null)
    setNote(null)
    setSecret('')
  }

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setProblem(null)
    try {
      await action()
    } catch (err) {
      setProblem((err as Error).message)
      setSecret('')
    } finally {
      setBusy(false)
    }
  }

  const google = () => run(auth.loginWithGoogle)

  if (view === 'pin') {
    return (
      <Frame
        lead="Bolo, aur kaam ho jaye. Floor phone sign-in."
        below={
          firebaseOn ? (
            <button className={linkCls} onClick={() => go('sign-in')}>Sign in with email or Google</button>
          ) : (
            'Forgot your PIN? Ask your manager.'
          )
        }
      >
        <form className="contents" onSubmit={(e: FormEvent) => (e.preventDefault(), run(() => auth.loginWithPin(email.trim(), secret)))}>
          <Field label="Login ID">
            <input className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" autoCapitalize="none" required autoFocus />
          </Field>
          <Field label="PIN">
            <input
              className={`${inputCls} tracking-[0.5em]`}
              value={secret}
              onChange={(e) => setSecret(e.target.value.replace(/\D/g, '').slice(0, 6))}
              type="password"
              inputMode="numeric"
              autoComplete="current-password"
              required
            />
          </Field>
          <Problem text={problem} />
          <button disabled={busy} className={primaryCls}>{busy ? 'Signing in…' : 'Sign in'}</button>
        </form>
      </Frame>
    )
  }

  if (view === 'reset') {
    return (
      <Frame lead="We'll email you a link to set a new password." below={<button className={linkCls} onClick={() => go('sign-in')}>Back to sign in</button>}>
        <form
          className="contents"
          onSubmit={(e: FormEvent) => (
            e.preventDefault(),
            run(async () => {
              await auth.resetPassword(email.trim())
              setNote(`If ${email.trim()} has an account, a reset link is on its way.`)
            })
          )}
        >
          <Field label="Email">
            <input className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} type="email" inputMode="email" autoComplete="email" required autoFocus />
          </Field>
          <Problem text={problem} />
          {note && <p role="status" className="border-l-4 border-go bg-floor px-3 py-2 text-[15px]">{note}</p>}
          <button disabled={busy} className={primaryCls}>{busy ? 'Sending…' : 'Send reset link'}</button>
        </form>
      </Frame>
    )
  }

  const signingUp = view === 'sign-up'
  return (
    <Frame
      lead={signingUp ? 'New on the floor? Ask for an account. Your manager approves it.' : 'Bolo, aur kaam ho jaye. Sign in to start your shift.'}
      below={
        <div className="flex flex-col gap-2">
          {signingUp ? (
            <span>Already have an account? <button className={linkCls} onClick={() => go('sign-in')}>Sign in</button></span>
          ) : (
            <span>New here? <button className={linkCls} onClick={() => go('sign-up')}>Create an account</button></span>
          )}
          {pinOn && (
            <span>Shared floor phone? <button className={linkCls} onClick={() => go('pin')}>Use login ID and PIN</button></span>
          )}
        </div>
      }
    >
      <GoogleButton onClick={google} busy={busy} />
      <Or />
      <form
        className="contents"
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          run(async () => {
            if (signingUp) {
              await auth.signUpWithEmail(name.trim(), email.trim(), secret)
              await auth.requestAccess(name.trim(), language)
            } else {
              await auth.loginWithEmail(email.trim(), secret)
            }
          })
        }}
      >
        {signingUp && (
          <Field label="Your name">
            <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required minLength={2} />
          </Field>
        )}
        <Field label="Email">
          <input className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} type="email" inputMode="email" autoComplete="email" autoCapitalize="none" required />
        </Field>
        <Field label="Password">
          <input
            className={inputCls}
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            type="password"
            autoComplete={signingUp ? 'new-password' : 'current-password'}
            minLength={signingUp ? 6 : undefined}
            required
          />
        </Field>
        {signingUp && <LanguagePicker value={language} onChange={setLanguage} />}
        <Problem text={problem} />
        <button disabled={busy} className={primaryCls}>
          {busy ? (signingUp ? 'Creating…' : 'Signing in…') : signingUp ? 'Create account' : 'Sign in'}
        </button>
        {!signingUp && (
          <button type="button" className={`${linkCls} self-start text-[15px]`} onClick={() => go('reset')}>
            Forgot your password?
          </button>
        )}
      </form>
    </Frame>
  )
}

/** A Firebase sign-in without an approved KaamAI account: finish the request, or wait. */
export function AccountGate() {
  const { status, account, requestAccess, refresh, logout } = useAuth()
  const [name, setName] = useState(account?.name ?? '')
  const [language, setLanguage] = useState('hinglish')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  // While waiting, check now and then so approval lets them straight in.
  useEffect(() => {
    if (status !== 'pending') return
    const t = setInterval(() => void refresh().catch(() => {}), 15000)
    return () => clearInterval(t)
  }, [status, refresh])

  const signOut = <button className={linkCls} onClick={() => void logout()}>Sign out</button>

  if (status === 'needs-profile') {
    return (
      <Frame lead={`Signed in as ${account?.email}. Tell us who you are, and your manager will let you in.`} below={signOut}>
        <form
          className="contents"
          onSubmit={async (e: FormEvent) => {
            e.preventDefault()
            setBusy(true)
            setProblem(null)
            try {
              await requestAccess(name.trim(), language)
            } catch (err) {
              setProblem((err as Error).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          <Field label="Your name">
            <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required minLength={2} autoFocus />
          </Field>
          <LanguagePicker value={language} onChange={setLanguage} />
          <Problem text={problem} />
          <button disabled={busy} className={primaryCls}>{busy ? 'Sending…' : 'Ask for access'}</button>
        </form>
      </Frame>
    )
  }

  if (status === 'rejected') {
    return (
      <Frame lead="Your manager didn't approve this account." below={signOut}>
        <p className="text-[17px]">If you work here, ask your manager to add you, or sign in with your work account.</p>
      </Frame>
    )
  }

  return (
    <Frame lead="Request sent. Your manager approves new accounts on the desk." below={signOut}>
      <div className="flex items-center gap-3">
        <span className="waiting inline-block h-3 w-3 rounded-full bg-hazard" aria-hidden />
        <p className="text-[17px] font-semibold">Waiting for approval</p>
      </div>
      <p className="text-[16px] text-ink-soft">
        {account?.name ? `${account.name}, ` : ''}this page lets you in by itself once you're approved. You can close it and come back later.
      </p>
      <button
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          await refresh().catch(() => {})
          setBusy(false)
        }}
        className="rounded-lg border-2 border-ink/15 py-3 text-[17px] font-semibold hover:border-ink disabled:opacity-50"
      >
        {busy ? 'Checking…' : 'Check again'}
      </button>
    </Frame>
  )
}
