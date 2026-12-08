import { useState } from 'react'
import { act, type Today } from '../api/client'
import { span } from './format'

const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** Agents working now, and what to think about while each does: from the same context. */
export function Agents({ today }: { today: Today }) {
  if (!today.agents.length) return null
  return (
    <section className="workday-panel agent-panel" aria-labelledby="agent-title">
      <h2 id="agent-title">Agents at work</h2>
      <ul className="agents">
        {today.agents.map(a => (
          <li key={a.thread} className="agent">
            <span className="agent-dot" aria-hidden="true" />
            <strong>{a.thread}</strong>
            <span className="muted">~{span(a.minutes_left)} left{a.serves ? ` · for ${a.serves}` : ''}</span>
            {a.while_you_wait && <p className="agent-wait">{a.while_you_wait}</p>}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** How today changed: every revision Threadline made to the living plan,
 *  why, and how each new piece of work was fitted in. The latest can be put back. */
export function Timeline({ today, set }: { today: Today; set: (t: Today) => void }) {
  const [all, setAll] = useState(false)
  const revs = [...today.revisions].reverse()
  if (!revs.length) return null
  const shown = all ? revs : revs.slice(0, 3)
  return (
    <section className="space-y-3" id="plan-history" aria-labelledby="history-title">
      <h2 id="history-title">How today changed</h2>
      <ol className="timeline">
        {shown.map(r => (
          <li key={r.id} className={`rev ${r.reverted ? 'reverted' : ''} ${r.source}`}>
            <div className="rev-meta"><time dateTime={r.at}>{clock(r.at)}</time>
              {r.source === 'engagement' && <span>Shaped by Claude</span>}
              {r.reverted && <span>Reverted</span>}</div>
            <h3>{r.reason}</h3>
            {r.note && <p className="muted small">{r.note}</p>}
            {r.changes.length > 0 && <ul className="replan-changes">{r.changes.map((c, k) => <li key={k}>{c}</li>)}</ul>}
            {r.placements.map((p, k) => (
              <p key={k} className="placement small">
                <strong>{p.title}</strong>: {p.engagement}{p.minutes ? `, ${span(p.minutes)}` : ''}
                {p.joins ? ` · joins ${p.joins}` : ''}{p.overlaps_agent ? ` · fits while ${p.overlaps_agent} works` : ''}
                {p.changes_feasibility ? ' · the day no longer fits' : ''}{p.shorten_current ? ' · ends this block early' : ''}
                {p.why ? <span className="muted"> · {p.why}</span> : null}
              </p>
            ))}
            {r.concessions.length > 0 && <p className="muted small">To fit: {r.concessions.map(c => c.text).join(' · ')}</p>}
            {r.latest && !r.reverted && (
              <button className="btn-quiet small" onClick={() => act('replan.reverted', { workday: today.workday, replan_id: r.id }).then(set)}>
                Put the previous plan back</button>
            )}
          </li>
        ))}
      </ol>
      {revs.length > 3 && <button className="text-action small" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Show fewer changes' : `All ${revs.length} changes`}</button>}
    </section>
  )
}

/** One tap about something you just did that the plan didn't expect. Skipping is fine. */
export function Moment({ today, set }: { today: Today; set: (t: Today) => void }) {
  const m = today.moment
  const q = m ? today.questions[m.question_id] : null
  if (!m || !q) return null
  const answer = (choice: number) => act('reflection.answered', { question_id: q.id, cadence: 'moment', scope: m.id, choice }).then(set)
  const skip = () => act('reflection.skipped', { question_id: q.id, cadence: 'moment', scope: m.id }).then(set)
  return (
    <div className="card moment space-y-2">
      <p>{q.text}{m.thread ? <span className="muted"> ({m.thread})</span> : null}</p>
      <div className="chips">
        {q.scale.map((label, k) => <button key={k} className="chip" onClick={() => answer(k)}>{label}</button>)}
        <button className="text-action small" onClick={skip}>Skip</button>
      </div>
    </div>
  )
}
