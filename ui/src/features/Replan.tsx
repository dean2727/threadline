import { useState } from 'react'
import { act, type Today } from '../api/client'
import { span } from './format'

type Risk = NonNullable<Today['day_forecast']>['risks'][number]

const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
const STATUS: Record<string, string> = { on_track: 'On track', at_risk: 'Tight', over: 'Doesn’t fit' }

/** Where the rest of the day stands: what's left against the time you have, as a range. */
export function Forecast({ today }: { today: Today }) {
  const f = today.day_forecast
  if (!f) return null
  const range = f.need_low !== f.need_high
  const need = !range ? span(f.need_low)
    : f.need_high < 60 ? `${f.need_low}–${span(f.need_high)}` : `${span(f.need_low)} – ${span(f.need_high)}`
  const margin = f.left_min - f.need_high
  const scale = Math.max(f.left_min, f.need_high, 1)
  const width = (minutes: number) => `${(Math.max(0, minutes) / scale) * 100}%`
  return (
    <section className="workday-panel forecast" aria-labelledby="forecast-title">
      <header className="forecast-heading">
        <h2 id="forecast-title">Time budget</h2>
        <span className={`pill ${f.status}`}>{STATUS[f.status]}</span>
      </header>
      <dl className="forecast-budget">
        <div>
          <dt>Work remaining</dt><dd>{need}
            <span className={`budget-track ${f.status}`} aria-hidden="true">
              <span className="budget-range" style={{ width: width(f.need_high) }} />
              <span className="budget-work" style={{ width: width(f.need_low) }} />
            </span>
          </dd>
        </div>
        <div>
          <dt>Time available</dt><dd>{span(f.left_min)}
            <span className="budget-track" aria-hidden="true"><span className="budget-available" style={{ width: width(f.left_min) }} /></span>
          </dd>
        </div>
      </dl>
      <p className="budget-margin">{margin === 0 ? 'The estimate fills the time available.' :
        <><strong>{span(Math.abs(margin))}</strong> {margin > 0 ? 'to spare' : 'over budget'}{range && ' at the high estimate'}</>}
      </p>
      {f.calibration !== 1 && <p className="muted small">Work estimate adjusted ×{f.calibration.toFixed(2)} for your recent blocks.</p>}
      {f.risks.map(r => <RiskNote key={r.id} r={r} />)}
    </section>
  )
}

function RiskNote({ r }: { r: Risk }) {
  const [copied, setCopied] = useState(false)
  const copy = () => navigator.clipboard?.writeText(r.heads_up).then(() => setCopied(true))
  return (
    <div className="card risk">
      <p><strong>{r.title}</strong>{r.owed_to ? ` for ${r.owed_to}` : ''} is due {clock(r.deadline)}.{' '}
        {r.chain_bound
          ? `Its own work can’t land before ${clock(r.finish_low)}, whatever else moves. Tell them early.`
          : `It lands around ${clock(r.finish_low)}–${clock(r.finish_high)}: tight.`}</p>
      <p className="heads-up">“{r.heads_up}”</p>
      <div className="actions"><button className="btn-quiet" onClick={copy}>{copied ? 'Copied' : 'Copy the heads-up'}</button>
        <span className="muted small">Nothing is sent for you.</span></div>
    </div>
  )
}

/** An updated rest-of-day. Your plan stands until you take it. */
export function Replan({ today, set }: { today: Today; set: (t: Today) => void }) {
  const [open, setOpen] = useState(false)
  const r = today.replan
  if (!r) return null
  const decide = (type: 'replan.accepted' | 'replan.dismissed') => act(type, { replan_id: r.id }).then(set)
  return (
    <section className="card proposed replan space-y-2">
      <div className="label">Updated plan for the rest of the day</div>
      <p><strong>{r.reason}.</strong></p>
      {r.changes.length > 0 && <ul className="replan-changes">{r.changes.map((c, k) => <li key={k}>{c}</li>)}</ul>}
      {r.concessions.length > 0 && <p className="muted small">To fit: {r.concessions.map(c => c.text).join(' · ')}</p>}
      {open && (
        <ol className="replan-blocks">
          {r.blocks.map((b, k) => <li key={k}><strong>{b.title}</strong> <span className="muted">{span(b.minutes)}</span>
            {b.items.length > 1 && <span className="muted small"> · {b.items.join(', ')}</span>}</li>)}
        </ol>
      )}
      <div className="actions">
        <button className="btn" onClick={() => decide('replan.accepted')}>Use updated plan</button>
        <button className="btn-quiet" onClick={() => decide('replan.dismissed')}>Keep current</button>
        <button className="text-action" onClick={() => setOpen(!open)}>{open ? 'Hide blocks' : 'See blocks'}</button>
      </div>
    </section>
  )
}

/** Commitments read from what you parked. One joins your day only when you confirm it. */
export function Commitments({ today, set }: { today: Today; set: (t: Today) => void }) {
  if (!today.commitments.length) return null
  return (
    <section className="space-y-3">
      <h2>Is this a commitment?</h2>
      <ul className="changes">{today.commitments.map(c => <Commitment key={c.id} c={c} set={set} />)}</ul>
    </section>
  )
}

function Commitment({ c, set }: { c: Today['commitments'][number]; set: (t: Today) => void }) {
  const [title, setTitle] = useState(c.title)
  const [minutes, setMinutes] = useState(c.minutes)
  const local = c.deadline ? new Date(c.deadline) : null
  const [due, setDue] = useState(local ? `${String(local.getHours()).padStart(2, '0')}:${String(local.getMinutes()).padStart(2, '0')}` : '')
  const confirm = () => {
    let deadline: string | undefined
    if (due) {
      const [h, m] = due.split(':').map(Number)
      const d = local ? new Date(local) : new Date()
      d.setHours(h, m, 0, 0)
      deadline = d.toISOString()
    }
    return act('commitment.confirmed', { proposal_id: c.id, title, minutes, ...(deadline ? { deadline } : {}) }).then(set)
  }
  return (
    <li className="card proposed space-y-2">
      <p className="muted small">From: “{c.capture}”</p>
      <input type="text" aria-label="What is owed" value={title} onChange={e => setTitle(e.target.value)} className="w-full" />
      <p className="commit-fields">
        {c.owed_to && <span>for <strong>{c.owed_to}</strong></span>}
        <label>due <input type="time" value={due} onChange={e => setDue(e.target.value)} /></label>
        <label><input type="number" min={5} step={5} value={minutes} onChange={e => setMinutes(Number(e.target.value))} /> min of yours</label>
      </p>
      <div className="actions">
        <button className="btn" onClick={confirm}>Add to today</button>
        <button className="btn-quiet" onClick={() => act('commitment.dismissed', { proposal_id: c.id }).then(set)}>Just a note</button>
      </div>
    </li>
  )
}
