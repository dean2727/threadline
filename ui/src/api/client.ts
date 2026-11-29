// Talks to the daemon. Types come from schema.gen.ts (generated: `make gen`).
import { useCallback, useEffect, useState } from 'react'
import type { components } from './schema.gen'

export type Today = components['schemas']['TodayView']
export type Block = components['schemas']['BlockView']
export type Question = components['schemas']['QuestionView']
export type Answer = components['schemas']['AnswerView']

export class Unauthorized extends Error {}

async function call(path: string, init?: RequestInit): Promise<Today> {
  const r = await fetch(path, { credentials: 'same-origin', ...init })
  if (r.status === 401) throw new Unauthorized('Open Threadline with `threadline open`.')
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? `HTTP ${r.status}`)
  return r.json()
}

export const newId = () => crypto.randomUUID()

/** Send one of your inputs. The action ID is made once, so a retry is recognised. */
export async function act(type: string, fields: Record<string, unknown> = {}, actionId: string = newId()): Promise<Today> {
  const body = JSON.stringify({ action_id: actionId, type, ...fields })
  const send = () => call('/api/act', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
  try {
    return await send()
  } catch (e) {
    if (e instanceof TypeError) return send() // network blip: same action ID
    throw e
  }
}

/** Today's view, refreshed whenever the daemon commits anything. */
export function useToday(): { today: Today | null; error: string | null; set: (t: Today) => void } {
  const [today, setToday] = useState<Today | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    call('/api/today').then((t) => { setToday(t); setError(null) }).catch((e: Error) => setError(e.message))
  }, [])
  useEffect(() => {
    load()
    const es = new EventSource('/api/events')
    es.onmessage = () => load()
    const tick = setInterval(load, 30_000)
    return () => { es.close(); clearInterval(tick) }
  }, [load])
  return { today, error, set: setToday }
}
