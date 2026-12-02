import { useEffect, useId, useRef, useState } from 'react'
import { useVoice, type Line, type PendingAction, type Status, type ToolEvent } from './useVoice'

interface Employee {
  id: number
  name: string
  role: string
  language: string
}

export default function App() {
  const [employees, setEmployees] = useState<Employee[]>([])
  const [employeeId, setEmployeeId] = useState<number | null>(null)
  const voice = useVoice(employeeId)
  const live = voice.status === 'live'
  const me = employees.find((e) => e.id === employeeId)

  useEffect(() => {
    fetch('/api/employees')
      .then((r) => r.json())
      .then((list: Employee[]) => {
        setEmployees(list)
        setEmployeeId((id) => id ?? list[0]?.id ?? null)
      })
      .catch(() => undefined)
  }, [])

  const toggle = live ? voice.stop : voice.start

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-20 bg-floor/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <span className="font-stencil text-[28px] leading-none tracking-wide">KaamAI</span>
          <div className="flex items-center gap-3">
            <Connection status={voice.status} />
            <label className="flex items-center gap-2 rounded-full bg-paper py-1 pr-1 pl-1 shadow-[0_1px_0_rgb(28_36_51/0.15)]">
              <span className="grid size-8 place-items-center rounded-full bg-ink text-sm font-semibold text-paper">
                {me ? initials(me.name) : '–'}
              </span>
              <span className="sr-only">Who is talking</span>
              <select
                className="max-w-40 cursor-pointer appearance-none bg-transparent pr-3 text-[15px] font-medium outline-none disabled:cursor-not-allowed"
                value={employeeId ?? ''}
                disabled={live}
                onChange={(e) => setEmployeeId(Number(e.target.value))}
              >
                {employees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name}
                    {e.role === 'manager' ? ' (manager)' : ''}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        <div className="hazard-tape h-1.5" aria-hidden />
      </header>

      <main className="mx-auto grid w-full max-w-6xl flex-1 gap-x-10 gap-y-6 px-4 pt-6 pb-40 sm:px-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:pb-10">
        <section className="flex flex-col gap-6">
          <div className="hidden flex-col items-center gap-5 pt-4 lg:flex">
            <MicDial status={voice.status} speaking={voice.speaking} level={voice.level} onClick={toggle} />
            <StatusLine status={voice.status} speaking={voice.speaking} />
          </div>
          {voice.error && <ErrorNote error={voice.error} />}
          <Challan action={voice.action} />
          <div className="hidden lg:block">
            <TypeBox disabled={!live} onSend={voice.sendText} />
          </div>
        </section>

        <section className="flex min-h-0 flex-col gap-8">
          <Conversation lines={voice.lines} name={me?.name.split(' ')[0] ?? 'You'} live={live} />
          <Activity tools={voice.tools} />
        </section>
      </main>

      {/* Phone dock: mic and typing stay under the thumb. */}
      <div className="fixed inset-x-0 bottom-0 z-20 border-t border-ink/10 bg-floor/95 px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))] backdrop-blur lg:hidden">
        <div className="mx-auto flex max-w-xl items-center gap-3">
          <MicDial compact status={voice.status} speaking={voice.speaking} level={voice.level} onClick={toggle} />
          <div className="min-w-0 flex-1">
            <StatusLine compact status={voice.status} speaking={voice.speaking} />
            <TypeBox disabled={!live} onSend={voice.sendText} />
          </div>
        </div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- header */

function Connection({ status }: { status: Status }) {
  const text = { idle: 'Offline', connecting: 'Connecting', live: 'Live', error: 'Problem' }[status]
  const dot = {
    idle: 'bg-ink-soft/40',
    connecting: 'bg-hazard-deep animate-pulse',
    live: 'bg-go',
    error: 'bg-hold',
  }[status]
  return (
    <span className="flex items-center gap-2 text-[15px] text-ink-soft" role="status">
      <span className={`size-2.5 rounded-full ${dot}`} />
      {text}
    </span>
  )
}

/* ---------------------------------------------------------------- mic */

function MicDial(props: { status: Status; speaking: boolean; level: number; onClick: () => void; compact?: boolean }) {
  const { status, speaking, level, onClick, compact } = props
  const live = status === 'live'
  const listening = live && !speaking
  const size = compact ? 'size-[72px]' : 'size-48'
  // The ring grows with the employee's voice, so they can see they're being heard.
  const ring = listening ? 6 + level * (compact ? 18 : 36) : 0

  return (
    <button
      onClick={onClick}
      disabled={status === 'connecting'}
      aria-label={live ? 'Stop listening' : 'Start talking to KaamAI'}
      aria-pressed={live}
      style={{ boxShadow: ring ? `0 0 0 ${ring}px rgb(255 196 0 / 0.35)` : undefined }}
      className={[
        'relative shrink-0 rounded-full transition-[box-shadow,background-color] duration-100',
        'focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-ink',
        size,
        speaking ? 'bg-ink text-hazard' : 'bg-hazard text-ink hover:bg-hazard-deep',
        status === 'connecting' ? 'opacity-60' : '',
      ].join(' ')}
    >
      <span className="absolute inset-[10%] rounded-full border-2 border-current opacity-25" aria-hidden />
      {speaking ? (
        <SpeakingBars compact={compact} />
      ) : live ? (
        <svg viewBox="0 0 24 24" className={`mx-auto ${compact ? 'size-7' : 'size-14'}`} fill="currentColor" aria-hidden>
          <rect x="6.5" y="6.5" width="11" height="11" rx="2.5" />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" className={`mx-auto ${compact ? 'size-8' : 'size-16'}`} fill="currentColor" aria-hidden>
          <path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.93V21h2v-2.07A7 7 0 0 0 19 12h-2Z" />
        </svg>
      )}
    </button>
  )
}

function SpeakingBars({ compact }: { compact?: boolean }) {
  return (
    <span className={`mx-auto flex items-center justify-center gap-1 ${compact ? 'h-7' : 'h-14 gap-1.5'}`} aria-hidden>
      {[0.5, 0.9, 0.65, 1, 0.55].map((h, i) => (
        <span
          key={i}
          className={`rounded-full bg-current motion-safe:animate-pulse ${compact ? 'w-1' : 'w-2'}`}
          style={{ height: `${h * 100}%`, animationDelay: `${i * 120}ms`, animationDuration: '700ms' }}
        />
      ))}
    </span>
  )
}

function StatusLine({ status, speaking, compact }: { status: Status; speaking: boolean; compact?: boolean }) {
  const [main, hint] =
    status === 'connecting'
      ? ['Connecting…', '']
      : status === 'live'
        ? speaking
          ? ['KaamAI is speaking', 'Talk anytime to interrupt']
          : ['Listening — boliye', 'Hindi, Marathi, English, ya mix']
        : ['Tap the mic and speak', '“Order 4521 ke 40 cartons Pune dispatch karo”']
  if (compact) {
    return <p className="mb-1.5 truncate text-[15px] font-semibold">{main}</p>
  }
  return (
    <div className="text-center" aria-live="polite">
      <p className="text-2xl font-semibold tracking-tight">{main}</p>
      <p className="mt-1 text-[17px] text-ink-soft">{hint}</p>
    </div>
  )
}

function ErrorNote({ error }: { error: string }) {
  const text = /permission|notallowed/i.test(error)
    ? 'Microphone is blocked. Allow mic access in the browser, or type your command below.'
    : /GEMINI_API_KEY/.test(error)
      ? 'Voice is not set up on the server: add GEMINI_API_KEY to backend/.env and restart it.'
      : error
  return <p className="border-l-4 border-hold bg-paper px-4 py-3 text-[15px] leading-snug">{text}</p>
}

/* ---------------------------------------------------------------- challan */

const KIND_LABEL: Record<string, string> = {
  create_shipment: 'New shipment',
  update_dispatch_status: 'Shipment status',
  record_delivery: 'Delivery record',
  confirm_action: 'Confirmation',
}

function stampFor(a: PendingAction): { text: string; color: string } | null {
  if (a.status === 'blocked') return { text: 'HOLD', color: 'text-hold' }
  if (a.status === 'cancelled' || a.status === 'superseded') return { text: a.status === 'cancelled' ? 'CANCELLED' : 'REPLACED', color: 'text-ink-soft' }
  if (a.status === 'committed') {
    const s = String(a.result?.shipment_status ?? 'saved')
    return { text: s === 'created' ? 'PACKED' : s.toUpperCase(), color: 'text-stamp' }
  }
  return null
}

function Challan({ action }: { action: PendingAction | null }) {
  if (!action) {
    return (
      <div className="rounded-sm border-2 border-dashed border-ink/20 px-5 py-6 text-[17px] leading-snug text-ink-soft">
        When you ask for a change, it appears here as a challan. Nothing is saved until you say <b className="text-ink">haan</b>.
      </div>
    )
  }
  const stamp = stampFor(action)
  const draft = action.status === 'draft'
  const shipmentId = action.result?.shipment_id as number | undefined
  return (
    <article
      key={`${action.id}-${action.status}`}
      className="relative overflow-hidden rounded-b-sm bg-paper shadow-[0_2px_0_rgb(28_36_51/0.08),0_12px_28px_-16px_rgb(28_36_51/0.35)]"
      aria-live="polite"
    >
      <div className="perforated h-2.5" aria-hidden />
      <div className="px-5 pt-3 pb-5 sm:px-6">
        <header className="flex items-baseline justify-between gap-3 border-b border-ink/15 pb-2">
          <h2 className="text-[17px] font-semibold">{KIND_LABEL[action.kind] ?? 'Action'}</h2>
          <span className="text-[15px] text-ink-soft tabular-nums">
            {shipmentId ? `Shipment #${shipmentId}` : action.id > 0 ? `Draft ${action.id}` : ''}
          </span>
        </header>
        <p className={`mt-3 text-[22px] leading-snug font-medium ${action.status === 'cancelled' ? 'line-through decoration-2 opacity-60' : ''}`}>
          {action.summary}
        </p>
        <p className={`mt-4 text-[17px] ${stamp ? "pr-48" : ""}`}>
          {draft && (
            <span className="waiting font-semibold">
              Bolo <span className="text-go">haan</span> to confirm, <span className="text-hold">nahi</span> to cancel
            </span>
          )}
          {action.status === 'committed' && <span className="text-ink-soft">Saved and logged.</span>}
          {action.status === 'blocked' && <span className="text-ink-soft">Nothing was saved.</span>}
        </p>
      </div>
      {stamp && (
        <span
          className={`stamp stamp-in pointer-events-none absolute right-4 bottom-4 px-3 py-0.5 text-[34px] leading-none tracking-wider ${stamp.color}`}
          aria-label={`Status: ${stamp.text.toLowerCase()}`}
        >
          {stamp.text}
        </span>
      )}
    </article>
  )
}

/* ---------------------------------------------------------------- conversation */

function Conversation({ lines, name, live }: { lines: Line[]; name: string; live: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [lines])
  return (
    <section aria-label="Conversation" className="flex flex-col">
      <h2 className="mb-3 text-lg font-semibold">Conversation</h2>
      <div className="flex max-h-[52vh] min-h-48 flex-col gap-3 overflow-y-auto pr-1">
        {lines.length === 0 && (
          <p className="text-[17px] text-ink-soft">
            {live ? 'Say what you need — stock, dispatch, delivery.' : 'Start talking and the conversation shows up here, in whatever language you speak.'}
          </p>
        )}
        {lines.map((l) => (
          <div key={l.id} className={`flex max-w-[88%] flex-col ${l.role === 'user' ? 'items-end self-end' : 'items-start self-start'}`}>
            <span className="mb-0.5 px-1 text-sm text-ink-soft">{l.role === 'user' ? name : 'KaamAI'}</span>
            <p
              className={`rounded-2xl px-4 py-2.5 text-[18px] leading-snug ${
                l.role === 'user' ? 'rounded-br-sm bg-ink text-paper' : 'rounded-bl-sm bg-paper'
              }`}
            >
              {l.text}
            </p>
          </div>
        ))}
        <div ref={end} />
      </div>
    </section>
  )
}

/* ---------------------------------------------------------------- activity */

function describe(t: ToolEvent): { text: string; tone: 'ok' | 'wait' | 'stop' | 'pending' } {
  const r = t.result
  const a = t.args as Record<string, unknown>
  const status = r?.status as string | undefined
  if (!r) return { text: `Working: ${t.tool.replaceAll('_', ' ')}…`, tone: 'pending' }
  if (status === 'blocked' || status === 'error') {
    if (r.reason === 'not_read_back' || r.reason === 'no_spoken_yes') return { text: 'Waited for a clear haan before saving', tone: 'wait' }
    return { text: `Stopped: ${String(r.error ?? 'not allowed')}`, tone: 'stop' }
  }
  if (status === 'needs_clarification' || status === 'not_found') {
    return { text: `Needs a detail: ${String(r.question ?? r.error ?? '')}`, tone: 'wait' }
  }
  switch (t.tool) {
    case 'check_stock': {
      const p = r.product as { name: string; unit: string } | undefined
      return { text: `Checked stock: ${r.available_total} ${p?.unit ?? ''} of ${p?.name ?? a.product}`, tone: 'ok' }
    }
    case 'get_order':
      return { text: `Looked up order ${r.order_ref} for ${r.customer}`, tone: 'ok' }
    case 'get_shipment':
      return { text: `Looked up shipment #${r.shipment_id}: ${r.status}`, tone: 'ok' }
    case 'create_shipment':
    case 'update_dispatch_status':
    case 'record_delivery':
      return { text: `Drafted for read-back: ${String(r.read_back ?? '')}`, tone: 'wait' }
    case 'confirm_action':
      return { text: `Saved: ${String(r.message ?? `shipment #${r.shipment_id} ${r.shipment_status}`)}`, tone: 'ok' }
    case 'cancel_action':
      return { text: 'Cancelled the draft', tone: 'ok' }
    default:
      return { text: t.tool.replaceAll('_', ' '), tone: 'ok' }
  }
}

const TONE = {
  ok: 'bg-go',
  wait: 'bg-hazard-deep',
  stop: 'bg-hold',
  pending: 'bg-ink-soft/40 animate-pulse',
}

function Activity({ tools }: { tools: ToolEvent[] }) {
  return (
    <section aria-label="What KaamAI did">
      <h2 className="mb-3 text-lg font-semibold">What KaamAI did</h2>
      {tools.length === 0 ? (
        <p className="text-[17px] text-ink-soft">Every lookup and change is listed here as it happens.</p>
      ) : (
        <ol
          className="flex max-h-72 flex-col overflow-y-auto bg-no-repeat"
          style={{ backgroundImage: 'linear-gradient(rgb(28 36 51 / 0.15), rgb(28 36 51 / 0.15))', backgroundSize: '2px 100%', backgroundPosition: '4px 0' }}
        >
          {tools.map((t) => {
            const d = describe(t)
            return (
              <li key={t.id} className="relative py-2 pl-6 text-[16px] leading-snug" title={JSON.stringify(t.args)}>
                <span className={`absolute top-[15px] left-0 size-2.5 rounded-full ring-4 ring-floor ${TONE[d.tone]}`} aria-hidden />
                {d.text}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- typing */

function TypeBox({ disabled, onSend }: { disabled: boolean; onSend: (t: string) => void }) {
  const [text, setText] = useState('')
  const id = useId()
  return (
    <form
      className="flex gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) onSend(text.trim())
        setText('')
      }}
    >
      <label className="sr-only" htmlFor={id}>
        Type a command
      </label>
      <input
        id={id}
        className="min-w-0 flex-1 rounded-lg border-2 border-ink/15 bg-paper px-3 py-2.5 text-[16px] outline-none placeholder:text-ink-soft/70 focus:border-ink disabled:opacity-50"
        placeholder={disabled ? 'Start the mic to type here too' : 'Too noisy? Type it here'}
        value={text}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        disabled={disabled || !text.trim()}
        className="rounded-lg bg-ink px-5 text-[16px] font-semibold text-paper focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard disabled:opacity-35"
      >
        Send
      </button>
    </form>
  )
}

function initials(name: string): string {
  return name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
}
