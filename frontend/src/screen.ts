// Tap-to-do: run the same tools as voice from forms and buttons.
import { apiFetch } from './auth'
import { useCallback, useRef } from 'react'
import type { PendingAction } from './useVoice'

export type ToolResult = Record<string, unknown> & { ok?: boolean; status?: string }

interface Response {
  session_id: string
  result: ToolResult
  events: PendingAction[]
}

/**
 * Calls /api/ui/*. While a voice session is live, actions join it (so a tapped
 * draft can be confirmed by saying "haan"); otherwise a screen-only session is used.
 */
export function useScreen(
  employeeId: number | null,
  liveSessionId: string | null,
  onEvents?: (events: PendingAction[]) => void,
) {
  const screenSession = useRef<string | null>(null)
  const lastEmployee = useRef(employeeId)
  if (lastEmployee.current !== employeeId) {
    screenSession.current = null
    lastEmployee.current = employeeId
  }

  const call = useCallback(
    async (path: string, body: Record<string, unknown>): Promise<ToolResult> => {
      if (!employeeId) throw new Error('Pick who you are first.')
      const sessionId = liveSessionId ?? screenSession.current
      const r = await apiFetch(`/api/ui/${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ employee_id: employeeId, session_id: sessionId, ...body }),
      })
      const data = await r.json().catch(() => ({ detail: 'The KaamAI server did not answer. Check it is running and try again.' }))
      if (!r.ok) throw new Error(data.detail ?? 'Something went wrong. Try again.')
      const res = data as Response
      if (!liveSessionId) screenSession.current = res.session_id
      onEvents?.(res.events)
      return res.result
    },
    [employeeId, liveSessionId, onEvents],
  )

  return {
    /** newRequest: the first draft of a new form, so leftover drafts are replaced, not batched with it. */
    run: useCallback(
      (tool: string, args: Record<string, unknown>, newRequest = true) => call('tool', { tool, args, new_request: newRequest }),
      [call],
    ),
    confirm: useCallback((id?: number) => call('confirm', { pending_action_id: id ?? null }), [call]),
    cancel: useCallback((id?: number) => call('cancel', { pending_action_id: id ?? null }), [call]),
  }
}

export type Screen = ReturnType<typeof useScreen>

/** Upload a bill photo; returns the attachment id and URL. */
export async function uploadBill(file: File, employeeId: number | null): Promise<{ id: number; url: string }> {
  const form = new FormData()
  form.append('file', file)
  if (employeeId) form.append('employee_id', String(employeeId))
  const r = await apiFetch('/api/uploads', { method: 'POST', body: form })
  const data = await r.json().catch(() => ({ detail: 'The KaamAI server did not answer. Check it is running and try again.' }))
  if (!r.ok) throw new Error(data.detail ?? 'Upload failed.')
  return data
}

export async function postJSON<T>(url: string, body: unknown): Promise<T> {
  const r = await apiFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({ detail: 'The KaamAI server did not answer. Check it is running and try again.' }))
  if (!r.ok) throw new Error(data.detail ?? 'Something went wrong.')
  return data
}

export async function getJSON<T>(url: string): Promise<T> {
  const r = await apiFetch(url)
  if (!r.ok) throw new Error(`Could not load ${url}`)
  return r.json()
}
