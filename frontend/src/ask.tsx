// "Ask KaamAI" on the manager desk: quick questions by voice or by typing,
// answered from live data (today, stock, money owed, profit, approvals, SOPs).
import { useCallback, useEffect, useState } from 'react'
import { useScreen } from './screen'
import { Challan, LiveDot } from './ui'
import { useVoice, type PendingAction } from './useVoice'
import { ConnectionNote, Conversation, ErrorNote, MicDial, StatusLine, TalkControls, TypeBox } from './voice-ui'

const QUICK: [string, string][] = [
  ['Today', 'Aaj ka summary batao'],
  ['Low stock', 'Kya kya stock kam hai?'],
  ['Profit', 'Is mahine ka profit kitna hua?'],
  ['Who owes us', 'Kaun kaun customer kitna paisa dena hai?'],
  ['We owe', 'Suppliers ko kitna dena hai?'],
  ['Approvals', 'Kya koi approval pending hai?'],
]

export function AskKaamAI({ managerId, managerName }: { managerId: number | null; managerName: string }) {
  const [open, setOpen] = useState(false)
  const voice = useVoice(managerId)
  const live = voice.status === 'live'
  const { applyEvents, stop, pressStart, pressEnd } = voice
  const onEvents = useCallback((events: PendingAction[]) => applyEvents(events), [applyEvents])
  const screen = useScreen(managerId, voice.sessionId, onEvents)
  const [busy, setBusy] = useState(false)

  // Closing the panel ends the session: no mic left listening in the background.
  const close = useCallback(() => {
    setOpen(false)
    stop()
  }, [stop])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, close])

  async function tap(kind: 'confirm' | 'cancel') {
    setBusy(true)
    try {
      await (kind === 'confirm' ? screen.confirm() : screen.cancel())
    } finally {
      setBusy(false)
    }
  }

  const hold = voice.mode === 'hold'
  const micProps = {
    status: voice.status,
    speaking: voice.speaking,
    level: voice.level,
    hold,
    holding: voice.holding,
    onClick: live ? voice.stop : voice.start,
    onPressStart: pressStart,
    onPressEnd: pressEnd,
  }
  const pending = voice.actions.some((a) => a.status === 'draft' || a.status === 'awaiting_approval')

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="fixed right-4 bottom-4 z-30 flex items-center gap-2 rounded-full bg-hazard py-2 pr-5 pl-2 text-[16px] font-semibold text-on-hazard shadow-[0_8px_24px_-8px_rgb(28_36_51/0.5)] hover:bg-hazard-deep focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-ink sm:right-6 sm:bottom-6"
      >
        <span className="grid size-10 place-items-center rounded-full bg-on-hazard text-hazard">
          <svg viewBox="0 0 24 24" className="size-5" fill="currentColor" aria-hidden>
            <path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.93V21h2v-2.07A7 7 0 0 0 19 12h-2Z" />
          </svg>
        </span>
        Ask KaamAI
      </button>
    )
  }

  return (
    <aside
      aria-label="Ask KaamAI"
      className="fixed inset-x-0 bottom-0 z-30 flex h-[86dvh] flex-col rounded-t-2xl bg-floor shadow-[0_-12px_40px_-12px_rgb(28_36_51/0.45)] sm:inset-x-auto sm:top-0 sm:right-0 sm:h-auto sm:w-[420px] sm:rounded-none sm:border-l sm:border-ink/10"
    >
      <header className="flex items-center justify-between gap-3 border-b border-ink/10 px-4 py-3">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold">Ask KaamAI</h2>
          <LiveDot state={voice.status} label={{ idle: 'Off', connecting: 'Connecting', live: 'Live', error: 'Problem' }[voice.status]} />
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={() => voice.setMuted(!voice.muted)}
            aria-pressed={voice.muted}
            aria-label={voice.muted ? 'Turn spoken replies on' : 'Mute spoken replies'}
            title={voice.muted ? 'Replies are text only' : 'Replies are spoken'}
            className="rounded-full p-2 text-ink-soft hover:bg-paper"
          >
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
              <path d="M11 5 6 9H3v6h3l5 4V5Z" fill="currentColor" />
              {voice.muted ? <path d="m16 9 5 6m0-6-5 6" /> : <path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" />}
            </svg>
          </button>
          <button onClick={close} className="rounded-full p-2 text-ink-soft hover:bg-paper" aria-label="Close and end the session">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden>
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 pt-3">
        <div className="flex flex-wrap gap-2">
          {QUICK.map(([label, question]) => (
            <button
              key={label}
              onClick={() => voice.ask(question)}
              title={question}
              className="rounded-full border-2 border-ink/15 bg-paper px-3 py-1 text-[14px] font-semibold hover:border-ink"
            >
              {label}
            </button>
          ))}
        </div>
        <ConnectionNote text={voice.notice} />
        {voice.error && <ErrorNote error={voice.error} />}
        {pending && (
          <Challan items={voice.actions} busy={busy} onConfirm={() => void tap('confirm')} onCancel={() => void tap('cancel')} />
        )}
        <Conversation
          lines={voice.lines}
          name={managerName}
          live={live}
          title={null}
          maxH="max-h-none"
          empty="Ask about today, stock, money owed, profit, approvals or any SOP. Speak, type, or tap a question above."
        />
      </div>

      <footer className="border-t border-ink/10 px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))]">
        <div className="flex items-center gap-3">
          <MicDial compact {...micProps} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <StatusLine compact status={voice.status} speaking={voice.speaking} hold={hold} holding={voice.holding} replyMs={voice.replyMs} />
              <TalkControls compact mode={voice.mode} onMode={voice.setMode} live={live} onEnd={voice.stop} />
            </div>
            <TypeBox disabled={false} onSend={voice.ask} placeholder="Type a question…" />
          </div>
        </div>
      </footer>
    </aside>
  )
}
