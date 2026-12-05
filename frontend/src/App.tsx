import { useCallback, useEffect, useState } from 'react'
import { CameraButton, CameraPreview, useCamera } from './camera'
import { MyShipments, StockPage, type ShipmentAction } from './pages'
import { useScreen } from './screen'
import { DispatchSheet, PaymentSheet, ReceiveSheet, ShipmentActionSheet } from './sheets'
import { useAuth } from './auth'
import { Challan, describe, LiveDot, Timeline, TopBar } from './ui'
import { useVoice, type PendingAction, type ToolEvent } from './useVoice'
import { ConnectionNote, Conversation, CreditsPausedNote, ErrorNote, MicDial, StatusLine, TalkControls, TypeBox } from './voice-ui'

export type Tab = 'talk' | 'shipments' | 'stock'
type Open =
  | { sheet: 'dispatch' }
  | { sheet: 'payment' }
  | { sheet: 'receive'; sku?: string }
  | { sheet: 'shipment'; id: number; action: ShipmentAction }
  | null

/** The floor screen for the signed-in worker. The page (talk / shipments / stock) comes from the URL. */
export default function App({ tab }: { tab: Tab }) {
  const { user } = useAuth()
  const employeeId = user?.id ?? null
  const voice = useVoice(employeeId)
  const live = voice.status === 'live'
  const camera = useCamera(live, voice.sendJson)

  const toggle = live ? voice.stop : voice.start
  const hold = voice.mode === 'hold'
  const { pressStart, pressEnd } = voice

  // Laptop: hold Space to talk (unless typing in a field).
  useEffect(() => {
    if (!hold || !live) return
    const typing = (e: KeyboardEvent) => (e.target as HTMLElement).closest('input, textarea, select, [role=dialog]')
    const down = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !e.repeat && !typing(e)) {
        e.preventDefault()
        pressStart()
      }
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !typing(e)) pressEnd()
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [hold, live, pressStart, pressEnd])

  const micProps = {
    status: voice.status,
    speaking: voice.speaking,
    level: voice.level,
    hold,
    holding: voice.holding,
    onClick: toggle,
    onPressStart: pressStart,
    onPressEnd: pressEnd,
  }
  const [open, setOpen] = useState<Open>(null)
  const [busy, setBusy] = useState(false)
  const [tapProblem, setTapProblem] = useState<string | null>(null)

  const { applyEvents } = voice
  const onEvents = useCallback((events: PendingAction[]) => applyEvents(events), [applyEvents])
  const screen = useScreen(employeeId, voice.sessionId, onEvents)
  const close = useCallback(() => setOpen(null), [])

  // Confirm / Cancel on the challan: the same as saying "haan" / "nahi".
  async function tap(kind: 'confirm' | 'cancel') {
    setBusy(true)
    setTapProblem(null)
    try {
      const r = await (kind === 'confirm' ? screen.confirm() : screen.cancel())
      if (r.status === 'blocked') voice.showBlocked('confirm_action', String(r.error ?? 'Not saved.'))
    } catch (e) {
      setTapProblem((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar
        area="employee"
        page={tab}
        right={<LiveDot state={voice.status} label={{ idle: 'Offline', connecting: 'Connecting', live: 'Live', error: 'Problem' }[voice.status]} />}
      />

      <main className="mx-auto grid w-full max-w-6xl flex-1 grid-cols-[minmax(0,1fr)] gap-x-10 gap-y-6 px-4 pt-6 pb-40 sm:px-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:pb-10">
        <section className="flex flex-col gap-6">
          <div className="hidden flex-col items-center gap-5 pt-4 lg:flex">
            <MicDial {...micProps} />
            <StatusLine status={voice.status} speaking={voice.speaking} hold={hold} holding={voice.holding} replyMs={voice.replyMs} />
            <div className="flex items-center gap-3">
              <TalkControls mode={voice.mode} onMode={voice.setMode} live={live} onEnd={voice.stop} />
              <CameraButton camera={camera} live={live} />
            </div>
          </div>
          <CameraPreview camera={camera} />
          <ConnectionNote text={voice.notice} />
          {voice.creditsPaused && <CreditsPausedNote />}
          {voice.error && <ErrorNote error={voice.error} />}
          <Challan items={voice.actions} busy={busy} onConfirm={() => void tap('confirm')} onCancel={() => void tap('cancel')} />
          {tapProblem && <ErrorNote error={tapProblem} />}
          <div className="hidden lg:block">
            <TypeBox disabled={!live} onSend={voice.sendText} />
          </div>
        </section>

        <section className="flex min-h-0 flex-col gap-5">
          <QuickActions onPick={(sheet) => setOpen({ sheet })} />
          {tab === 'talk' && (
            <div className="flex flex-col gap-8">
              <Conversation lines={voice.lines} name={user?.name.split(' ')[0] ?? 'You'} live={live} />
              <Activity tools={voice.tools} />
            </div>
          )}
          {tab === 'shipments' && (
            <MyShipments employeeId={employeeId} version={voice.commits} onAction={(id, action) => setOpen({ sheet: 'shipment', id, action })} />
          )}
          {tab === 'stock' && <StockPage version={voice.commits} onReceive={(sku) => setOpen({ sheet: 'receive', sku })} />}
        </section>
      </main>

      {open?.sheet === 'dispatch' && <DispatchSheet screen={screen} onClose={close} />}
      {open?.sheet === 'payment' && <PaymentSheet screen={screen} onClose={close} />}
      {open?.sheet === 'receive' && <ReceiveSheet screen={screen} onClose={close} sku={open.sku} employeeId={employeeId} />}
      {open?.sheet === 'shipment' && (
        <ShipmentActionSheet screen={screen} onClose={close} shipmentId={open.id} action={open.action} />
      )}

      {/* Phone dock: mic and typing stay under the thumb. */}
      <div className="fixed inset-x-0 bottom-0 z-20 border-t border-ink/10 bg-floor/95 px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))] backdrop-blur lg:hidden">
        <div className="mx-auto flex max-w-xl items-center gap-3">
          <MicDial compact {...micProps} />
          <CameraButton compact camera={camera} live={live} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <StatusLine compact status={voice.status} speaking={voice.speaking} hold={hold} holding={voice.holding} replyMs={voice.replyMs} />
              <TalkControls compact mode={voice.mode} onMode={voice.setMode} live={live} onEnd={voice.stop} />
            </div>
            <TypeBox disabled={!live} onSend={voice.sendText} />
          </div>
        </div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- tabs and quick actions */

type Quick = 'dispatch' | 'receive' | 'payment'

function QuickActions({ onPick }: { onPick: (s: Quick) => void }) {
  const chips: [Quick, string][] = [
    ['dispatch', 'Dispatch an order'],
    ['receive', 'Stock aaya'],
    ['payment', 'Payment mila'],
  ]
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-[15px] text-ink-soft">Or tap:</span>
      {chips.map(([k, label]) => (
        <button
          key={k}
          onClick={() => onPick(k)}
          className="rounded-full border-2 border-ink/20 bg-paper px-3.5 py-1.5 text-[15px] font-semibold hover:border-ink focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-hazard"
        >
          {label}
        </button>
      ))}
    </div>
  )
}

function Activity({ tools }: { tools: ToolEvent[] }) {
  return (
    <section aria-label="What KaamAI did">
      <h2 className="mb-3 text-lg font-semibold">What KaamAI did</h2>
      <Timeline
        empty="Every lookup and change is listed here as it happens."
        items={tools.map((t) => ({ id: t.id, ...describe(t.tool, t.args, t.result), title: JSON.stringify(t.args) }))}
      />
    </section>
  )
}
