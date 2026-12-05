import { withToken } from './auth'
import { useCallback, useEffect, useRef, useState } from 'react'
import { MicStream, Speaker } from './audio'

export type Status = 'idle' | 'connecting' | 'live' | 'error'
/** hands-free: the server hears everything; hold: only while the mic is held (noisy floors). */
export type TalkMode = 'hands-free' | 'hold'

export interface Line {
  id: number
  role: 'user' | 'agent'
  text: string
}

export interface PendingAction {
  id: number
  kind: string
  summary: string
  risk: string
  status: 'draft' | 'committed' | 'cancelled' | 'superseded' | 'blocked' | 'awaiting_approval'
  result?: Record<string, unknown>
  needs_approval?: boolean
  reason?: string
  approver?: string
}

/** Keep the challan showing the current batch: drafts made together, then their outcome. */
function mergeAction(prev: PendingAction[], ev: PendingAction): PendingAction[] {
  if (ev.status === 'superseded') return prev.filter((a) => a.id !== ev.id)
  const i = prev.findIndex((a) => a.id === ev.id)
  if (i >= 0) {
    const copy = [...prev]
    copy[i] = { ...copy[i], ...ev }
    return copy
  }
  // While drafts are open, new items join the batch; otherwise a new card starts.
  const open = prev.some((a) => a.status === 'draft')
  return open ? [...prev.filter((a) => a.status !== 'blocked'), ev] : [ev]
}

export interface ToolEvent {
  id: number
  tool: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
}

let seq = 0
const IDLE_MS = 2 * 60 * 1000
// Guards that just mean "ask again": the draft stays on screen.
const CONFIRM_GUARDS = new Set(['not_read_back', 'no_spoken_yes'])
const WRITE_TOOLS = new Set([
  'create_order', 'create_shipment', 'update_dispatch_status', 'record_delivery', 'record_payment', 'record_expense',
  'amend_pending_action', 'confirm_action',
])

export function useVoice(employeeId: number | null) {
  const [status, setStatus] = useState<Status>('idle')
  const [error, setError] = useState<string | null>(null)
  // The store's AI credits are used up: voice is off until the owner recharges.
  const [creditsPaused, setCreditsPaused] = useState(false)
  const [lines, setLines] = useState<Line[]>([])
  const [actions, setActions] = useState<PendingAction[]>([])
  const [tools, setTools] = useState<ToolEvent[]>([])
  const [speaking, setSpeaking] = useState(false)
  const [level, setLevel] = useState(0)
  const [mode, setModeState] = useState<TalkMode>(() => (localStorage.getItem('kaam-talk-mode') as TalkMode) || 'hands-free')
  const [holding, setHolding] = useState(false)
  // Seconds from the end of your speech to the first reply audio (streaming check).
  const [replyMs, setReplyMs] = useState<number | null>(null)
  const [muted, setMutedState] = useState(false)
  const mutedRef = useRef(false)
  // Typed before the session was ready: sent as soon as it is.
  const queued = useRef<string[]>([])
  const modeRef = useRef(mode)
  const holdingRef = useRef(false)
  const [sessionId, setSessionId] = useState<string | null>(null)
  // Bumps whenever something is saved, so lists on other tabs can refresh.
  const [commits, setCommits] = useState(0)

  // Shown briefly when the connection drops and comes back.
  const [notice, setNotice] = useState<string | null>(null)
  // The person wants to be connected (not stopped); a drop then reconnects into the same session.
  const wanted = useRef(false)
  const lastSession = useRef<string | null>(null)
  const retries = useRef(0)
  const retryTimer = useRef<number | null>(null)
  const startRef = useRef<(resume?: unknown) => Promise<void>>(async () => undefined)
  // Last time anyone spoke, typed or tapped: an idle open mic is still billed, so it closes itself.
  const lastActivity = useRef(Date.now())

  const ws = useRef<WebSocket | null>(null)
  const mic = useRef<MicStream | null>(null)
  const speaker = useRef<Speaker | null>(null)

  // A finished agent turn closes its bubble, so the next reply starts a new one.
  const turnDone = useRef(false)

  const addText = useCallback((role: Line['role'], text: string) => {
    const fresh = turnDone.current
    turnDone.current = false
    setLines((prev) => {
      const last = prev[prev.length - 1]
      if (last && last.role === role && !fresh) {
        return [...prev.slice(0, -1), { ...last, text: last.text + text }]
      }
      return [...prev, { id: ++seq, role, text }].slice(-40)
    })
  }, [])

  const stop = useCallback(() => {
    wanted.current = false
    lastSession.current = null
    retries.current = 0
    if (retryTimer.current) window.clearTimeout(retryTimer.current)
    retryTimer.current = null
    setNotice(null)
    mic.current?.stop()
    mic.current = null
    speaker.current?.interrupt()
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: 'stop' }))
    ws.current?.close()
    ws.current = null
    setStatus('idle')
    setSpeaking(false)
    setLevel(0)
    setSessionId(null)
  }, [])

  const start = useCallback(async (resumeId?: unknown) => {
    // Called from buttons (with a click event) or by the reconnect timer (with a session id).
    const resume = typeof resumeId === 'string' ? resumeId : undefined
    if (!employeeId) return
    if (retryTimer.current) window.clearTimeout(retryTimer.current)
    retryTimer.current = null
    if (!resume) lastSession.current = null
    wanted.current = true
    if (!resume) setError(null)
    if (!resume) setCreditsPaused(false)
    setStatus('connecting')
    speaker.current ??= new Speaker()
    speaker.current.onActivity = setSpeaking
    // Unlocking audio needs a tap; a reconnect (no tap) must not wait on it or it would hang.
    if (resume) void speaker.current.resume()
    else await speaker.current.resume()

    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const greet = !resume && queued.current.length === 0 // opened for a typed question: answer it, no greeting
    const again = resume ? `&resume=${encodeURIComponent(resume)}` : ''
    const sock = new WebSocket(withToken(`${proto}://${location.host}/ws/voice?greet=${greet}${again}`))
    sock.binaryType = 'arraybuffer'
    ws.current = sock

    sock.onmessage = async (e) => {
      if (e.data instanceof ArrayBuffer) {
        if (!mutedRef.current) speaker.current?.play(e.data)
        return
      }
      const ev = JSON.parse(e.data)
      switch (ev.type) {
        case 'ready':
          if (ws.current !== sock) return
          setStatus('live')
          setSessionId(ev.session_id)
          lastSession.current = ev.session_id
          retries.current = 0
          if (ev.reconnected) {
            setError(null)
            setNotice(ev.resumed ? 'Back online. Same conversation.' : 'Back online. Your draft is still here.')
            window.setTimeout(() => setNotice(null), 4000)
          }
          for (const text of queued.current.splice(0)) {
            sock.send(JSON.stringify({ type: 'text', text }))
          }
          try {
            mic.current = new MicStream()
            await mic.current.start((pcm) => {
              // In hold-to-talk mode, audio only leaves the phone while the button is held.
              const open = modeRef.current === 'hands-free' || holdingRef.current
              if (open && sock.readyState === WebSocket.OPEN) sock.send(pcm)
              const s = new Int16Array(pcm)
              let sum = 0
              for (let i = 0; i < s.length; i += 4) sum += (s[i] / 0x8000) ** 2
              setLevel(Math.min(1, Math.sqrt(sum / (s.length / 4)) * 6))
            })
          } catch (err) {
            setError(`Microphone: ${(err as Error).message}`)
          }
          break
        case 'transcript':
          lastActivity.current = Date.now()
          addText(ev.role, ev.text)
          break
        case 'latency':
          setReplyMs(ev.first_audio_ms)
          break
        case 'turn_complete':
          turnDone.current = true
          break
        case 'interrupted':
          speaker.current?.interrupt()
          break
        case 'vad':
          // The worker started talking over the reply: stop playing at once. Reply audio
          // arrives faster than it plays, so 'interrupted' alone can come too late (or never).
          if (ev.state === 'start') speaker.current?.interrupt()
          break
        case 'tool_call':
          lastActivity.current = Date.now()
          setTools((t) => [{ id: ++seq, tool: ev.tool, args: ev.args ?? {} }, ...t].slice(0, 30))
          break
        case 'tool_result':
          if (ev.result?.status === 'blocked' && WRITE_TOOLS.has(ev.tool) && !CONFIRM_GUARDS.has(ev.result.reason)) {
            setActions((prev) => mergeAction(prev, { id: -++seq, kind: ev.tool, summary: ev.result.error ?? 'Not allowed.', risk: 'high', status: 'blocked', result: ev.result }))
          }
          setTools((t) => {
            const i = t.findIndex((x) => x.tool === ev.tool && !x.result)
            if (i === -1) return t
            const copy = [...t]
            copy[i] = { ...copy[i], result: ev.result }
            return copy
          })
          break
        case 'pending_action':
          setActions((prev) => mergeAction(prev, ev))
          if (ev.status === 'committed') setCommits((c) => c + 1)
          break
        case 'notice':
          setNotice(ev.text)
          break
        case 'credits_paused':
          // The server closes the call (code 4402) after one last spoken line; no reconnecting.
          setCreditsPaused(true)
          break
        case 'error':
          // Mid-conversation failures reconnect (see onclose); a failure before we ever got going is shown.
          if (!lastSession.current) {
            setError(ev.error)
            setStatus('error')
          }
          break
      }
    }
    sock.onclose = (e) => {
      if (ws.current !== sock) return
      mic.current?.stop()
      mic.current = null
      ws.current = null
      setSpeaking(false)
      setLevel(0)
      // Dropped while in use (wifi, server restart, Gemini session limit): reconnect into the same session.
      const session = lastSession.current
      if (e.code === 4402) {
        setCreditsPaused(true)
        setNotice(null)
        wanted.current = false
        lastSession.current = null
        setStatus('idle')
        return
      }
      if (wanted.current && session && e.code !== 4401 && retries.current < 14) {
        const wait = Math.min(5000, 500 * 2 ** retries.current) // about a minute in all
        retries.current += 1
        setStatus('connecting')
        setNotice('Connection dropped. Reconnecting…')
        retryTimer.current = window.setTimeout(() => void startRef.current(session), wait)
        return
      }
      if (wanted.current && session) {
        setError('Lost the connection to KaamAI. Tap the mic to start again.')
        setNotice(null)
        setStatus('error')
        wanted.current = false
        lastSession.current = null
        return
      }
      setStatus((s) => (s === 'error' ? s : 'idle'))
    }
    sock.onerror = () => {
      if (lastSession.current) return // onclose retries
      setError('Could not reach the KaamAI server.')
      setStatus('error')
    }
  }, [employeeId, addText])
  startRef.current = start

  const setMode = useCallback((m: TalkMode) => {
    modeRef.current = m
    setModeState(m)
    localStorage.setItem('kaam-talk-mode', m)
  }, [])

  /** Hold-to-talk: start sending audio (and cut off the agent if it is speaking). */
  const pressStart = useCallback(() => {
    if (holdingRef.current) return
    lastActivity.current = Date.now()
    holdingRef.current = true
    setHolding(true)
    speaker.current?.interrupt()
  }, [])

  /** Released: tell the server the speech ended, so the reply starts right away. */
  const pressEnd = useCallback(() => {
    if (!holdingRef.current) return
    holdingRef.current = false
    setHolding(false)
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: 'audio_end' }))
  }, [])

  const sendText = useCallback(
    (text: string) => {
      if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: 'text', text }))
    },
    [],
  )

  /** Typed question: sends now if connected, otherwise connects first and sends when ready. */
  const ask = useCallback(
    (text: string) => {
      lastActivity.current = Date.now()
      if (ws.current?.readyState === WebSocket.OPEN) {
        ws.current.send(JSON.stringify({ type: 'text', text }))
        return
      }
      queued.current.push(text)
      if (!ws.current && !retryTimer.current) void start()
    },
    [start],
  )

  const setMuted = useCallback((m: boolean) => {
    mutedRef.current = m
    setMutedState(m)
    if (m) speaker.current?.interrupt()
  }, [])

  /** Events from screen actions (forms, buttons) update the same challan. */
  const applyEvents = useCallback((events: PendingAction[]) => {
    for (const ev of events) {
      if ((ev as { type?: string }).type !== 'pending_action') continue
      setActions((prev) => mergeAction(prev, ev))
      if (ev.status === 'committed') setCommits((c) => c + 1)
    }
  }, [])

  /** A control message on the open socket (camera frames, camera off). Dropped if offline. */
  const sendJson = useCallback((msg: Record<string, unknown>) => {
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify(msg))
  }, [])

  const showBlocked = useCallback((tool: string, error: string) => {
    setActions((prev) => mergeAction(prev, { id: -++seq, kind: tool, summary: error, risk: 'high', status: 'blocked' }))
  }, [])

  // A different person picked: start with a clean challan.
  useEffect(() => setActions([]), [employeeId])

  useEffect(() => stop, [stop])

  // Hands-free streams (and bills) every second the mic is open, even in silence. After
  // two quiet minutes, end the session; one tap on the mic starts it again.
  useEffect(() => {
    if (status !== 'live') return
    lastActivity.current = Date.now()
    const timer = window.setInterval(() => {
      if (modeRef.current !== 'hands-free' || holdingRef.current) return
      if (Date.now() - lastActivity.current > IDLE_MS) {
        stop()
        setNotice('Mic turned off after 2 quiet minutes. Tap the mic to talk again.')
      }
    }, 5000)
    return () => window.clearInterval(timer)
  }, [status, stop])

  // Background tabs and sleeping phones delay timers: when the screen is back or the
  // network returns, retry a pending reconnect right away instead of waiting.
  useEffect(() => {
    const now = () => {
      const session = lastSession.current
      if (!retryTimer.current || !session || document.visibilityState !== 'visible') return
      window.clearTimeout(retryTimer.current)
      retryTimer.current = null
      void startRef.current(session)
    }
    document.addEventListener('visibilitychange', now)
    window.addEventListener('online', now)
    return () => {
      document.removeEventListener('visibilitychange', now)
      window.removeEventListener('online', now)
    }
  }, [])

  return {
    status, error, creditsPaused, notice, lines, actions, tools, speaking, level, sessionId, commits, applyEvents, showBlocked,
    mode, setMode, holding, pressStart, pressEnd, replyMs, start, stop, sendText, ask, muted, setMuted, sendJson,
  }
}
