import { useState, type FormEvent } from 'react'
import { useAuth } from './auth'

const inputCls = 'w-full rounded-lg border-2 border-ink/15 bg-paper px-4 py-3 text-[18px] outline-none focus:border-ink'

export default function Login() {
  const { mode, loginWithPin, loginWithEmail } = useAuth()
  const [id, setId] = useState('')
  const [secret, setSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const firebase = mode === 'firebase'

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setProblem(null)
    try {
      await (firebase ? loginWithEmail(id.trim(), secret) : loginWithPin(id.trim(), secret))
    } catch (err) {
      setProblem((err as Error).message)
      setSecret('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <div className="hazard-tape h-1.5" aria-hidden />
      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-sm">
          <h1 className="font-stencil text-[56px] leading-none tracking-wide">KaamAI</h1>
          <p className="mt-2 text-[17px] text-ink-soft">Bolo, aur kaam ho jaye. Sign in to start your shift.</p>

          <form onSubmit={submit} className="mt-8 overflow-hidden rounded-b-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]">
            <div className="perforated h-2.5" aria-hidden />
            <div className="flex flex-col gap-4 px-5 pt-3 pb-6">
              <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
                {firebase ? 'Email' : 'Login ID'}
                <input
                  className={inputCls}
                  value={id}
                  onChange={(e) => setId(e.target.value)}
                  autoComplete="username"
                  autoCapitalize="none"
                  inputMode={firebase ? 'email' : 'text'}
                  type={firebase ? 'email' : 'text'}
                  required
                  autoFocus
                />
              </label>
              <label className="flex flex-col gap-1.5 text-[15px] font-semibold">
                {firebase ? 'Password' : 'PIN'}
                <input
                  className={`${inputCls} ${firebase ? '' : 'tracking-[0.5em]'}`}
                  value={secret}
                  onChange={(e) => setSecret(firebase ? e.target.value : e.target.value.replace(/\D/g, '').slice(0, 6))}
                  type="password"
                  inputMode={firebase ? 'text' : 'numeric'}
                  autoComplete="current-password"
                  required
                />
              </label>
              {problem && (
                <p role="alert" className="border-l-4 border-hold bg-floor px-3 py-2 text-[15px]">
                  {problem}
                </p>
              )}
              <button
                disabled={busy}
                className="mt-1 rounded-lg bg-ink py-3.5 text-[18px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-50"
              >
                {busy ? 'Signing in…' : 'Sign in'}
              </button>
            </div>
          </form>
          <p className="mt-4 text-[14px] text-ink-soft">
            {firebase ? 'Forgot your password? Ask your manager to reset it.' : 'Forgot your PIN? Ask your manager.'}
          </p>
        </div>
      </main>
    </div>
  )
}
