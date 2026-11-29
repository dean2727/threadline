import { useState } from 'react'
import { act } from '../api/client'
import type { Props } from './shared'

/** Retrieval comes first: explain yesterday's learning before seeing anything else. */
export function Morning({ today, set }: Props) {
  const eb = today.explain_back!
  const [text, setText] = useState('')
  const send = () =>
    act('reflection.answered', { question_id: 'morning.explain_back.v1', cadence: 'morning', scope: eb.scope, text }).then(set)
  const skip = () => act('reflection.skipped', { question_id: 'morning.explain_back.v1', cadence: 'morning', scope: eb.scope }).then(set)
  return (
    <div className="space-y-4">
      <div className="label">Before anything else</div>
      <h1 className="text-2xl font-semibold">Explain this without notes</h1>
      <p className="text-lg text-neutral-700">“{eb.asked}”</p>
      <p className="text-sm text-neutral-500">
        You wrote this {eb.scope}. Say it in your own words; nothing here is scored now. Grading happens later,
        without knowing which days were Threadline days.
      </p>
      <textarea className="w-full" rows={6} value={text} onChange={(e) => setText(e.target.value)} autoFocus
        placeholder="Type, or use your dictation tool" />
      <div className="flex gap-2">
        <button className="btn" disabled={!text.trim()} onClick={send}>Done</button>
        <button className="btn-quiet" onClick={skip}>Skip today</button>
      </div>
    </div>
  )
}

/** Feedback right after retrieval: what the record shows. */
export function Feedback({ today }: Pick<Props, 'today'>) {
  const eb = today.explain_back
  if (!eb || !eb.answered || eb.answer?.skipped) return null
  return (
    <details className="card proposed" open={eb.grading === 'done'}>
      <summary className="cursor-pointer text-sm font-medium">Yesterday’s explanation, compared with the record</summary>
      <div className="mt-2 space-y-2 text-sm">
        {eb.grading === 'done' && (
          <>
            <p><span className="label">The record shows</span><br />{eb.reference}</p>
            {eb.missing.length > 0 && (
              <p><span className="label">Not in your explanation</span><br />{eb.missing.join(' · ')}</p>
            )}
          </>
        )}
        {eb.grading === 'pending' && <p className="text-neutral-500">Comparing with the record…</p>}
        {eb.grading === 'waiting_for_credentials' && (
          <p className="text-neutral-500">Waiting for Claude credentials (<code>threadline llm set-key</code>). Your answer is saved.</p>
        )}
        {eb.grading === 'failed' && <p className="text-neutral-500">The comparison failed. Your answer is saved.</p>}
      </div>
    </details>
  )
}
