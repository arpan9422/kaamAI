import { useCallback, useEffect, useRef, useState } from 'react'
import { MicStream, Speaker } from './audio'

export type Status = 'idle' | 'connecting' | 'live' | 'error'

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
  status: 'draft' | 'committed' | 'cancelled' | 'superseded' | 'blocked'
  result?: Record<string, unknown>
}

export interface ToolEvent {
  id: number
  tool: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
}

let seq = 0
// Guards that just mean "ask again": the draft stays on screen.
const CONFIRM_GUARDS = new Set(['not_read_back', 'no_spoken_yes'])
const WRITE_TOOLS = new Set(['create_shipment', 'update_dispatch_status', 'record_delivery', 'confirm_action'])

export function useVoice(employeeId: number | null) {
  const [status, setStatus] = useState<Status>('idle')
  const [error, setError] = useState<string | null>(null)
  const [lines, setLines] = useState<Line[]>([])
  const [action, setAction] = useState<PendingAction | null>(null)
  const [tools, setTools] = useState<ToolEvent[]>([])
  const [speaking, setSpeaking] = useState(false)
  const [level, setLevel] = useState(0)

  const ws = useRef<WebSocket | null>(null)
  const mic = useRef<MicStream | null>(null)
  const speaker = useRef<Speaker | null>(null)

  const addText = useCallback((role: Line['role'], text: string) => {
    setLines((prev) => {
      const last = prev[prev.length - 1]
      if (last && last.role === role) {
        return [...prev.slice(0, -1), { ...last, text: last.text + text }]
      }
      return [...prev, { id: ++seq, role, text }].slice(-40)
    })
  }, [])

  const stop = useCallback(() => {
    mic.current?.stop()
    mic.current = null
    speaker.current?.interrupt()
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: 'stop' }))
    ws.current?.close()
    ws.current = null
    setStatus('idle')
    setSpeaking(false)
    setLevel(0)
  }, [])

  const start = useCallback(async () => {
    if (!employeeId) return
    setError(null)
    setStatus('connecting')
    speaker.current ??= new Speaker()
    speaker.current.onActivity = setSpeaking
    await speaker.current.resume()

    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const sock = new WebSocket(`${proto}://${location.host}/ws/voice?employee_id=${employeeId}`)
    sock.binaryType = 'arraybuffer'
    ws.current = sock

    sock.onmessage = async (e) => {
      if (e.data instanceof ArrayBuffer) {
        speaker.current?.play(e.data)
        return
      }
      const ev = JSON.parse(e.data)
      switch (ev.type) {
        case 'ready':
          setStatus('live')
          try {
            mic.current = new MicStream()
            await mic.current.start((pcm) => {
              if (sock.readyState === WebSocket.OPEN) sock.send(pcm)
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
          addText(ev.role, ev.text)
          break
        case 'interrupted':
          speaker.current?.interrupt()
          break
        case 'tool_call':
          setTools((t) => [{ id: ++seq, tool: ev.tool, args: ev.args ?? {} }, ...t].slice(0, 30))
          break
        case 'tool_result':
          if (ev.result?.status === 'blocked' && WRITE_TOOLS.has(ev.tool) && !CONFIRM_GUARDS.has(ev.result.reason)) {
            setAction({ id: -++seq, kind: ev.tool, summary: ev.result.error ?? 'Not allowed.', risk: 'high', status: 'blocked', result: ev.result })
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
          setAction(ev)
          break
        case 'error':
          setError(ev.error)
          setStatus('error')
          break
      }
    }
    sock.onclose = () => {
      mic.current?.stop()
      mic.current = null
      setStatus((s) => (s === 'error' ? s : 'idle'))
    }
    sock.onerror = () => {
      setError('Could not reach the KaamAI server.')
      setStatus('error')
    }
  }, [employeeId, addText])

  const sendText = useCallback(
    (text: string) => {
      if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: 'text', text }))
    },
    [],
  )

  useEffect(() => stop, [stop])

  return { status, error, lines, action, tools, speaking, level, start, stop, sendText }
}
