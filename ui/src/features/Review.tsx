import { useCallback, useEffect, useState } from 'react'
import { act, review as load, type Review as R } from '../api/client'

const day = (iso: string) => new Date(iso + 'T12:00').toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
const n = (v: number | null | undefined, d = 1) => (v == null ? '–' : v.toFixed(d))

/** A bar for a value on a fixed scale; empty when there's no value. */
function Bar({ v, max }: { v: number | null; max: number }) {
  return <span className="rbar" aria-hidden="true"><i style={{ width: v == null ? 0 : `${Math.max(4, (v / max) * 100)}%` }} /></span>
}

/** Week and month in review: how the days went, comparison days alongside,
 *  the questions you asked, and how Threadline's judges score against your labels. */
export function Review({ close }: { close: () => void }) {
  const [days, setDays] = useState(7)
  const [r, setR] = useState<R | null>(null)
  const refresh = useCallback(() => { load(days).then(setR).catch(() => setR(null)) }, [days])
  useEffect(() => { refresh() }, [refresh])
  const label = (type: string, fields: Record<string, unknown>) => act(type, fields).then(refresh)
  if (!r) return <section className="review"><p className="muted">Loading your review…</p></section>
  const worked = r.days.filter(x => x.condition !== 'comparison')
  const base = r.days.filter(x => x.condition === 'comparison')
  const avg = (xs: (number | null)[]) => { const v = xs.filter((x): x is number => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null }
  return (
    <section className="review space-y-8">
      <div className="review-head">
        <h1>{days === 7 ? 'Your week' : 'Your month'}</h1>
        <div className="actions">
          <button className={days === 7 ? 'btn' : 'btn-quiet'} onClick={() => setDays(7)}>Week</button>
          <button className={days === 30 ? 'btn' : 'btn-quiet'} onClick={() => setDays(30)}>Month</button>
          <button className="text-action" onClick={close}>Back to today</button>
        </div>
      </div>

      <div className="tiles">
        <div className="tile"><span className="label">Explain-back</span><strong>{n(avg(worked.map(x => x.explain_back)))}</strong><span className="muted small">of 4 · comparison days {n(avg(base.map(x => x.explain_back)))}</span></div>
        <div className="tile"><span className="label">Question quality</span><strong>{n(avg(worked.map(x => x.questions)))}</strong><span className="muted small">of 4 · comparison days {n(avg(base.map(x => x.questions)))}</span></div>
        <div className="tile"><span className="label">Held, then switched</span><strong>{worked.reduce((a, x) => a + x.switches, 0)}/{worked.reduce((a, x) => a + x.holds, 0)}</strong><span className="muted small">fewer attempts over weeks is the goal</span></div>
        <div className="tile"><span className="label">Your blocks run</span><strong>×{r.block_calibration.toFixed(2)}</strong><span className="muted small">switching costs you ~{r.switch_min} min</span></div>
      </div>

      <div className="tiles">
        <div className="tile"><span className="label">You predict, then explain</span>
          <strong>{r.prediction_bias == null ? '–' : `${r.prediction_bias > 0 ? '+' : ''}${r.prediction_bias.toFixed(1)}`}</strong>
          <span className="muted small">{r.prediction_bias == null ? 'needs a few days of both' : r.prediction_bias > 0.5 ? 'you expect to explain more than you do' : r.prediction_bias < -0.5 ? 'you explain more than you expect' : 'your predictions hold'}</span></div>
        <div className="tile"><span className="label">Continuity</span><strong>{n(r.continuity)}</strong><span className="muted small">of 4, from your block check-ins</span></div>
        <div className="tile"><span className="label">Why you switched</span>
          <strong>{Object.entries(r.switch_reasons).sort((a, b) => b[1] - a[1])[0]?.[0] ?? '–'}</strong>
          <span className="muted small">{Object.entries(r.switch_reasons).map(([k, v]) => `${k} ${v}`).join(' · ') || 'no reasons given yet'}</span></div>
      </div>

      {r.predictions.length > 0 && (
        <section className="space-y-3">
          <div className="label">Predict, then test</div>
          <table className="review-days">
            <thead><tr><th>Day</th><th>You predicted</th><th>Next morning, graded blind</th></tr></thead>
            <tbody>{r.predictions.map(x => (
              <tr key={x.workday}><td>{day(x.workday)}</td><td><Bar v={x.predicted} max={4} /> {n(x.predicted)}</td><td><Bar v={x.graded} max={4} /> {x.graded}</td></tr>
            ))}</tbody>
          </table>
        </section>
      )}

      <Reflect r={r} answer={label} />

      <section className="space-y-3">
        <div className="label">Day by day</div>
        <table className="review-days">
          <thead><tr><th>Day</th><th>Done</th><th>Blocks</th><th>Explain-back</th><th>Questions</th><th>Held / switched</th><th>Growth</th></tr></thead>
          <tbody>{r.days.map(x => (
            <tr key={x.workday} className={x.condition === 'comparison' ? 'comparison' : ''}>
              <td>{day(x.workday)}{x.condition === 'comparison' && <span className="tag">comparison</span>}</td>
              <td>{x.completed}/{x.intentions}</td>
              <td>{x.blocks_finished}/{x.blocks_run}</td>
              <td><Bar v={x.explain_back} max={4} /> {n(x.explain_back)}</td>
              <td><Bar v={x.questions} max={4} /> {n(x.questions)}</td>
              <td>{x.holds} / {x.switches}</td>
              <td>{x.growth_prompts}</td>
            </tr>
          ))}</tbody>
        </table>
        {!r.days.length && <p className="muted">No days in this range yet.</p>}
      </section>

      {r.profile.length > 0 && (
        <section className="space-y-3">
          <div className="label">About you, for you to decide</div>
          <ul className="changes">{r.profile.map(p => (
            <li key={p.id} className={`card ${p.status === 'accepted' ? 'yours' : 'proposed'}`}>
              <p>{p.text}</p>
              {p.evidence.length > 0 && <p className="muted small">{p.evidence.join(' · ')}</p>}
              {p.status === 'proposed' ? (
                <div className="actions">
                  <button className="btn" onClick={() => label('profile.accepted', { proposal_id: p.id })}>{p.kind === 'growth_area' ? 'Make it a growth area' : 'Yes, worth a look'}</button>
                  <button className="btn-quiet" onClick={() => label('profile.dismissed', { proposal_id: p.id })}>No</button>
                </div>
              ) : <p className="muted small">In your profile.</p>}
            </li>
          ))}</ul>
        </section>
      )}

      {r.questions.length > 0 && (
        <section className="space-y-3">
          <div className="label">Your questions to agents</div>
          {r.patterns[0] && <p className="context-line">{r.patterns[0]}</p>}
          <ul className="changes">{r.questions.map(q => (
            <li key={`${q.request_id}#${q.n}`} className="card question">
              <p><span className="score">{q.score}/4</span> “{q.quote}…” <span className="muted small">{day(q.workday)}</span></p>
              {q.sharper && <p className="sharper">Sharper: {q.sharper}</p>}
              {q.strength && <p className="muted small">{q.strength}</p>}
              <div className="actions">
                <span className="muted small">Fair grade?</span>
                <button className={q.fair === true ? 'btn' : 'btn-quiet'} onClick={() => label('judgment.rated', { request_id: q.request_id, n: q.n, agree: true })}>Fair</button>
                <button className={q.fair === false ? 'btn' : 'btn-quiet'} onClick={() => label('judgment.rated', { request_id: q.request_id, n: q.n, agree: false })}>Not fair</button>
              </div>
            </li>
          ))}</ul>
        </section>
      )}

      <section className="space-y-3">
        <div className="label">How Threadline’s judgments score against yours</div>
        <table className="review-days evals">
          <tbody>{r.evals.map(e => (
            <tr key={e.name}><td>{e.name}</td><td>{e.value == null ? '–' : e.value}</td><td className="muted small">{e.detail} · {e.n} labels</td></tr>
          ))}</tbody>
        </table>
        {r.growth_areas.length > 0 && <p className="muted small">Your growth areas: {r.growth_areas.join(', ')}</p>}
        <p className="muted small">Estimates you correct run ×{r.estimate_ratio.toFixed(2)} of the ones sized from your code; forecasts use that.</p>
      </section>
    </section>
  )
}

/** The weekly reflection (and the monthly add-on), answered here. Skips are fine. */
function Reflect({ r, answer }: { r: R; answer: (type: string, fields: Record<string, unknown>) => Promise<unknown> }) {
  const [text, setText] = useState<Record<string, string>>({})
  const qs = r.reflection.filter(q => !q.id.startsWith('monthly.') || new Date().getDate() >= 25 || r.weekly[q.id])
  if (!qs.length) return null
  const cadence = (id: string) => (id.startsWith('monthly.') ? 'monthly' : 'weekly')
  return (
    <section className="space-y-3">
      <div className="label">Reflect on the week</div>
      <ol className="reflect">{qs.map(q => {
        const a = r.weekly[q.id]
        return (
          <li key={q.id} className="card space-y-2">
            <p>{q.text}{q.id.startsWith('monthly.') && <span className="tag">monthly</span>}</p>
            {a ? <p className="muted small">{a.skipped ? 'Skipped' : a.text ?? q.scale[a.choice ?? 0]}</p>
              : q.kind === 'text' ? (
                <div className="flex gap-2">
                  <input type="text" className="min-w-0 flex-1" aria-label={q.text} value={text[q.id] ?? ''} onChange={e => setText({ ...text, [q.id]: e.target.value })} />
                  <button className="btn-quiet" disabled={!(text[q.id] ?? '').trim()}
                    onClick={() => answer('reflection.answered', { question_id: q.id, cadence: cadence(q.id), scope: r.week, text: text[q.id] })}>Save</button>
                  <button className="text-action small" onClick={() => answer('reflection.skipped', { question_id: q.id, cadence: cadence(q.id), scope: r.week })}>Skip</button>
                </div>
              ) : (
                <div className="chips">{q.scale.map((s, k) => (
                  <button key={k} className="chip" onClick={() => answer('reflection.answered', { question_id: q.id, cadence: cadence(q.id), scope: r.week, choice: k })}>{s}</button>
                ))}<button className="text-action small" onClick={() => answer('reflection.skipped', { question_id: q.id, cadence: cadence(q.id), scope: r.week })}>Skip</button></div>
              )}
          </li>
        )
      })}</ol>
      <p className="muted small">Your growth focus becomes a growth area: Threadline looks for chances to practise it in your work.</p>
    </section>
  )
}
