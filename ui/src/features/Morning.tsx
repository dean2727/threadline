import { useState } from 'react'
import { act } from '../api/client'
import type { Props } from './shared'

export function Morning({ today, set }: Props) {
  const eb = today.explain_back!
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function send(skip: boolean) {
    setBusy(true)
    setError('')
    try {
      set(await act(skip ? 'reflection.skipped' : 'reflection.answered', {
        question_id: 'morning.explain_back.v1', cadence: 'morning', scope: eb.scope, ...(skip ? {} : { text }),
      }))
    } catch {
      setError('Couldn’t save just now. Your words are still here.')
    } finally { setBusy(false) }
  }
  return <section className="journal">
    <div className="chapter"><span aria-hidden="true">☀</span>Morning recall</div>
    <h1>What stayed with you?</h1>
    <blockquote><small>Your note from yesterday</small>{eb.asked}</blockquote>
    <label className="field-label" htmlFor="recall">How would you explain it from memory?</label>
    <textarea id="recall" className="journal-input" rows={3} value={text} onChange={e => setText(e.target.value)} placeholder="In your own words…" />
    <div className="actions"><button className="btn" disabled={busy || !text.trim()} onClick={() => send(false)}>Save and continue →</button>
      <button className="text-action" disabled={busy} onClick={() => send(true)}>Skip today</button></div>
    {error && <p role="alert" className="error-note">{error}</p>}
  </section>
}

export function Feedback({ today }: Pick<Props, 'today'>) {
  const eb = today.explain_back
  if (!eb || !eb.answered || eb.answer?.skipped) return null
  return <details className="aside-note"><summary>Revisit yesterday’s explanation</summary>
    {eb.grading === 'done' ? <>
      <p>{eb.reference}</p>
      {eb.missing.length > 0 && <p><strong>More from the session</strong><br />{eb.missing.join(' · ')}</p>}
    </> : <p>{eb.grading === 'pending' ? 'Your answer is saved. Preparing feedback…' : eb.grading === 'failed' ?
      'Your answer is saved. Feedback is unavailable.' : 'Your answer is saved. Feedback will be prepared once Claude is connected.'}</p>}
  </details>
}
