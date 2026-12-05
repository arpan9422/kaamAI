// Voice pieces shared by the floor screen and the manager desk: mic, status, talk mode,
// conversation and the typing box.
import { useEffect, useId, useRef, useState } from 'react'
import type { Line, Status, TalkMode } from './useVoice'

/** Hands-free vs hold-to-talk, plus ending the session when the mic button is press-to-talk. */
export function TalkControls(props: { mode: TalkMode; onMode: (m: TalkMode) => void; live: boolean; onEnd: () => void; compact?: boolean }) {
  const { mode, onMode, live, onEnd, compact } = props
  return (
    <div className={`flex items-center gap-2 ${compact ? '' : 'mt-1'}`}>
      <div className="flex rounded-full bg-floor-deep p-0.5 text-[13px]" role="group" aria-label="How to talk">
        {(
          [
            ['hands-free', compact ? 'Free' : 'Hands-free'],
            ['hold', compact ? 'Hold' : 'Hold to talk'],
          ] as [TalkMode, string][]
        ).map(([m, label]) => (
          <button
            key={m}
            aria-pressed={mode === m}
            onClick={() => onMode(m)}
            className={`rounded-full px-2.5 py-1 font-semibold ${mode === m ? 'bg-paper shadow-sm' : 'text-ink-soft'}`}
          >
            {label}
          </button>
        ))}
      </div>
      {live && mode === 'hold' && (
        <button onClick={onEnd} className="text-[13px] font-semibold text-ink-soft underline">
          End
        </button>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- mic */

export function MicDial(props: {
  status: Status
  speaking: boolean
  level: number
  onClick: () => void
  compact?: boolean
  hold: boolean
  holding: boolean
  onPressStart: () => void
  onPressEnd: () => void
}) {
  const { status, speaking, level, onClick, compact, hold, holding, onPressStart, onPressEnd } = props
  const live = status === 'live'
  const pressToTalk = hold && live
  const listening = live && !speaking && (!hold || holding)
  const size = compact ? 'size-[72px]' : 'size-48'
  // The ring grows with the employee's voice, so they can see they're being heard.
  const ring = listening ? 6 + level * (compact ? 18 : 36) : 0

  return (
    <button
      onClick={pressToTalk ? undefined : onClick}
      onPointerDown={pressToTalk ? (e) => {
        e.currentTarget.setPointerCapture(e.pointerId)
        onPressStart()
      } : undefined}
      onPointerUp={pressToTalk ? onPressEnd : undefined}
      onPointerCancel={pressToTalk ? onPressEnd : undefined}
      onContextMenu={pressToTalk ? (e) => e.preventDefault() : undefined}
      disabled={status === 'connecting'}
      aria-label={pressToTalk ? 'Hold to talk' : live ? 'Stop listening' : 'Start talking to KaamAI'}
      aria-pressed={pressToTalk ? holding : live}
      style={{ touchAction: 'none', ...(ring ? { boxShadow: `0 0 0 ${ring}px rgb(255 196 0 / 0.35)` } : {}) }}
      className={[
        'relative shrink-0 rounded-full transition-[box-shadow,background-color] duration-100',
        'focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-ink',
        size,
        speaking ? 'bg-on-hazard text-hazard' : 'bg-hazard text-on-hazard hover:bg-hazard-deep',
        status === 'connecting' ? 'opacity-60' : '',
      ].join(' ')}
    >
      <span className="absolute inset-[10%] rounded-full border-2 border-current opacity-25" aria-hidden />
      {speaking && !holding ? (
        <SpeakingBars compact={compact} />
      ) : live && !pressToTalk ? (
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

export function StatusLine(props: { status: Status; speaking: boolean; compact?: boolean; hold?: boolean; holding?: boolean; replyMs?: number | null }) {
  const { status, speaking, compact, hold, holding, replyMs } = props
  const replied = replyMs != null ? `Replied in ${(replyMs / 1000).toFixed(1)} s` : ''
  const [main, hint] =
    status === 'connecting'
      ? ['Connecting…', '']
      : status === 'live'
        ? hold
          ? holding
            ? ['Listening — release to send', 'Hindi, Marathi, English, ya mix']
            : speaking
              ? ['KaamAI is speaking', 'Hold the mic to interrupt']
              : ['Hold the mic to talk', replied || 'On a laptop, hold Space']
          : speaking
            ? ['KaamAI is speaking', 'Talk anytime to interrupt']
            : ['Listening — boliye', replied || 'Hindi, Marathi, English, ya mix']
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

export function ErrorNote({ error }: { error: string }) {
  const text = /permission|notallowed/i.test(error)
    ? 'Microphone is blocked. Allow mic access in the browser, or type your command below.'
    : /GEMINI_API_KEY/.test(error)
      ? 'Voice is not set up on the server: add GEMINI_API_KEY to backend/.env and restart it.'
      : error
  return <p className="border-l-4 border-hold bg-paper px-4 py-3 text-[15px] leading-snug">{text}</p>
}

/** The store has used up its AI credits: say so plainly, and that tapping still works. */
export function CreditsPausedNote() {
  return (
    <div role="alert" className="bg-hold px-4 py-3 text-[16px] leading-snug text-paper">
      <b className="block text-[17px]">AI credits used up</b>
      Voice and camera are off until the owner recharges. Taps still work: use the buttons to dispatch, receive and record.
    </div>
  )
}

/** Connection news: dropped, reconnecting, back. Polite live region so screen readers hear it. */
export function ConnectionNote({ text }: { text: string | null }) {
  return (
    <p role="status" aria-live="polite" className={text ? 'border-l-4 border-hazard-deep bg-paper px-4 py-2 text-[15px]' : 'sr-only'}>
      {text ?? ''}
    </p>
  )
}

/* ---------------------------------------------------------------- conversation */

export function Conversation(props: { lines: Line[]; name: string; live: boolean; title?: string | null; empty?: string; maxH?: string }) {
  const { lines, name, live, title = 'Conversation', empty, maxH = 'max-h-[52vh]' } = props
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [lines])
  return (
    <section aria-label="Conversation" className="flex flex-col">
      {title && <h2 className="mb-3 text-lg font-semibold">{title}</h2>}
      <div className={`flex ${maxH} min-h-48 flex-col gap-3 overflow-y-auto pr-1`}>
        {lines.length === 0 && (
          <p className="text-[17px] text-ink-soft">
            {empty ?? (live ? 'Say what you need — stock, dispatch, delivery.' : 'Start talking and the conversation shows up here, in whatever language you speak.')}
          </p>
        )}
        {lines.map((l) => (
          <div key={l.id} translate="no" className={`flex max-w-[88%] flex-col ${l.role === 'user' ? 'items-end self-end' : 'items-start self-start'}`}>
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

/* ---------------------------------------------------------------- typing */

export function TypeBox({ disabled, onSend, placeholder }: { disabled: boolean; onSend: (t: string) => void; placeholder?: string }) {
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
        placeholder={placeholder ?? (disabled ? 'Start the mic to type here too' : 'Too noisy? Type it here')}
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
