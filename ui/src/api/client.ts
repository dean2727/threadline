// Talks to the daemon. Types come from schema.gen.ts (generated: `make gen`).
import { useCallback, useEffect, useState } from 'react'
import type { components } from './schema.gen'

export type Today = components['schemas']['TodayView']
export type Block = components['schemas']['BlockView']
export type Question = components['schemas']['QuestionView']
export type Answer = components['schemas']['AnswerView']
export type Review = components['schemas']['ReviewView']

export class Unauthorized extends Error {}

async function call<T = Today>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { credentials: 'same-origin', ...init })
  if (r.status === 401 || r.status === 403) throw new Unauthorized('Open Threadline at http://threadline.localhost:47821')
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? `HTTP ${r.status}`)
  return r.json()
}

export const newId = () => crypto.randomUUID()

export const review = (days: number) => call<Review>(`/api/review?days=${days}`)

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

/** Reload the page when a new UI build is on disk (the daemon serves it from
 *  disk, and the supervisor rebuilds it when the source changes). Drafts live in
 *  localStorage, so a reload keeps what you were typing. */
let loadedBuild: string | null = null
async function checkBuild() {
  try {
    const { ui } = await (await fetch('/api/build', { credentials: 'same-origin' })).json()
    if (loadedBuild === null) loadedBuild = ui
    else if (ui !== loadedBuild && ui !== 'none') location.reload()
  } catch { /* the daemon is restarting; the next check will catch up */ }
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
    checkBuild()
    const es = new EventSource('/api/events')
    es.onmessage = () => load()
    es.onopen = () => { load(); checkBuild() } // reconnects after every daemon restart
    const tick = setInterval(() => { load(); checkBuild() }, 30_000)
    return () => { es.close(); clearInterval(tick) }
  }, [load])
  return { today, error, set: setToday }
}
