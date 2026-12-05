import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { STORE_CODE_KEY, useAuth } from './auth'
import { LanguageSwitch } from './i18n'
import { ThemeSwitch } from './theme'

export const inputCls = 'w-full rounded-lg border-2 border-ink/15 bg-paper px-4 py-3 text-[18px] outline-none focus:border-ink'
export const primaryCls =
  'mt-1 rounded-lg bg-ink py-3.5 text-[18px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50'
export const linkCls = 'font-semibold text-ink underline decoration-ink/30 underline-offset-4 hover:decoration-ink'

export const LANGUAGES = [
  { value: 'hinglish', label: 'Hinglish' },
  { value: 'hindi', label: 'हिंदी' },
  { value: 'marathi', label: 'मराठी' },
  { value: 'english', label: 'English' },
]

type View = 'sign-in' | 'sign-up' | 'pin' | 'reset'

/** Page frame: hazard tape, the KaamAI mark, a line under it, then a ticket-style card. */
export function Frame(props: { lead: string; children: ReactNode; below?: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <div className="hazard-tape h-1.5" aria-hidden />
      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-sm">
          <div className="flex items-start justify-between gap-3">
            <h1 translate="no" className="font-stencil text-[56px] leading-none tracking-wide">KaamAI</h1>
            <div className="mt-2 flex flex-col items-end gap-2">
              <LanguageSwitch />
              <ThemeSwitch />
            </div>
          </div>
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

export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">
      {text}
    </p>
  ) : null
}

export function Field(props: { label: string; children: ReactNode }) {
  return <label className="flex flex-col gap-1.5 text-[15px] font-semibold">{props.label}{props.children}</label>
}

export function LanguagePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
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

/** Sign in. On the join, invite and start pages `lead` says what signing in is for, and
 *  PIN sign-in is hidden (those need an email or Google account). */
export default function Login({ lead, accountOnly = false }: { lead?: string; accountOnly?: boolean } = {}) {
  const auth = useAuth()
  const firebaseOn = auth.mode !== 'simple'
  const pinOn = auth.mode !== 'firebase' && !accountOnly
  const [view, setView] = useState<View>(firebaseOn ? 'sign-in' : 'pin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [secret, setSecret] = useState('')
  const savedCode = localStorage.getItem(STORE_CODE_KEY) ?? ''
  const [storeCode, setStoreCode] = useState(savedCode)
  const [editCode, setEditCode] = useState(!savedCode)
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
          <div className="flex flex-col gap-2">
            <span>Forgot your PIN? Ask your manager.</span>
            {firebaseOn && <button className={`${linkCls} self-start`} onClick={() => go('sign-in')}>Sign in with email or Google</button>}
          </div>
        }
      >
        <form className="contents" onSubmit={(e: FormEvent) => (e.preventDefault(), run(() => auth.loginWithPin(storeCode, email.trim(), secret)))}>
          {editCode ? (
            <Field label="Store code">
              <input
                className={`${inputCls} font-semibold tracking-[0.2em] uppercase`}
                value={storeCode}
                onChange={(e) => setStoreCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 8))}
                placeholder="On the poster at the dock"
                autoCapitalize="characters"
                autoComplete="organization"
              />
            </Field>
          ) : (
            <p className="flex items-baseline justify-between gap-3 text-[15px] text-ink-soft">
              <span>
                Store <span translate="no" className="font-semibold tracking-[0.15em] text-ink">{storeCode}</span>
              </span>
              <button type="button" className={linkCls} onClick={() => setEditCode(true)}>Change</button>
            </p>
          )}
          <Field label="Login ID">
            <input className={inputCls} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" autoCapitalize="none" required autoFocus={!editCode} />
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
      lead={lead ?? (signingUp ? 'Make your account. Then start your store, or join the one you work at.' : 'Bolo, aur kaam ho jaye. Sign in to start your shift.')}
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
