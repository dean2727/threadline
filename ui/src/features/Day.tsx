import { useState } from 'react'
import { act, type Block } from '../api/client'
import { PlanTree } from './PlanTree'
import { Changes, NeedsYou, Unplaced } from './Queue'
import { AllowPush, Gate } from './Gate'
import { Commitments, Forecast, Replan } from './Replan'
import { Agents, Moment, Timeline } from './Living'
import { span } from './format'
import { Section, type Props } from './shared'

export function Day({ today, set }: Props) {
  const [capture, setCapture] = useState('')
  const active = today.active
  const next = today.blocks.find((b) => b.state === 'next')
  const current = active ?? next
  const start = (b: Block) => act('block.started', { block_id: b.block_id }).then(set)
  const remaining = active?.minutes_left == null ? null : Math.max(0, active.minutes_left)
  const elapsed = active && remaining !== null ? Math.max(0, active.minutes - remaining) : 0
  const focused = active?.kind === 'deep' || active?.kind === 'development'

  return (
    <div className="day-sheet">
      <header className="workday-heading"><h1>Your workday</h1></header>
      <div className="workday-alert"><Gate today={today} set={set} /></div>
      <div className="workday-overview">
        <section className="focus-panel" aria-labelledby="focus-title">
          <p className="focus-status"><span aria-hidden="true" />{active ? 'In progress' : next ? 'Up next' : 'Between blocks'}
            {current?.context && <small>{current.context}</small>}</p>
          <h2 id="focus-title">{current?.title ?? 'Take a real break.'}</h2>
          {current?.engagement && <p className="focus-engagement">{current.engagement}</p>}
          {active ? (
            <>
              <div className="focus-time">
                <span>{active.due ? 'Time’s up. Wrap up at your next breakpoint.' : remaining === null ? `${span(active.minutes)} planned` : `${span(remaining)} left of ${span(active.minutes)}`}</span>
                {remaining !== null && active.minutes > 0 && <progress value={elapsed} max={active.minutes} aria-label="Block time elapsed" />}
              </div>
              {active.lines.length > 0 && <p>{active.lines.join(' · ')}</p>}
              {active.windows.length > 0 && <p><strong>While agents work.</strong> {active.windows.join(' · ')}</p>}
              {active.growth.length > 0 && <p><strong>Reason through yourself.</strong> {active.growth.join(', ')}</p>}
              {active.threads.length > 0 && <p><strong>Threads.</strong> {active.threads.join(', ')}</p>}
              <button className="btn" onClick={() => act('checkpoint.opened', { block_id: active.block_id }).then(set)}>Check in on this block</button>
              {focused && (
                <details className="focus-shortcuts"><summary>Focus block shortcuts</summary>
                  Prompts to other threads are held once with what waiting costs. Send again to switch.
                  Start a prompt with <code>;;</code> for growth mode, <code>;;r</code> to reveal, <code>;;off</code> to stop.
                </details>
              )}
            </>
          ) : next && (
            <>
              <p className="focus-time">{span(next.minutes)} planned</p>
              <button className="btn" onClick={() => start(next)}>Start this block <span aria-hidden="true">→</span></button>
            </>
          )}
        </section>
        {(today.day_forecast || today.agents.length > 0) && <div className="workday-status">
          <Forecast today={today} />
          <Agents today={today} />
        </div>}
      </div>
      <div className="workday-notices">
        <Moment today={today} set={set} />
        <Replan today={today} set={set} />
      </div>
      <div className="workday-layout">
        <section className="workday-panel plan-panel" aria-labelledby="plan-title">
          <header className="plan-heading">
            <h2 id="plan-title">Attention plan</h2>
            {today.revisions.length > 0 && <a className="text-action" href="#plan-history">View changes <span aria-hidden="true">↓</span></a>}
          </header>
          <PlanTree today={today} action={(b, close) => active || (b.state !== 'next' && b.state !== 'later') ? null
            : <button className={b.state === 'next' ? 'btn' : 'btn-quiet'} onClick={() => { close(); void start(b) }}>
              {b.state === 'next' ? 'Start this block' : 'Start this one instead'}</button>}
            onAct={(type, fields) => act(type, fields).then(set)} />
          {today.blocks.length === 0 && <p className="plan-empty muted">No blocks planned.</p>}
        </section>
        <div className="workday-sidebar">
          <NeedsYou today={today} set={set} focused={focused} />
          <Changes today={today} set={set} />
          <Commitments today={today} set={set} />
          <Timeline today={today} set={set} />
          <Section title="Capture">
            <form className="capture-form" onSubmit={(event) => {
              event.preventDefault()
              if (capture.trim()) void act('capture.added', { text: capture }).then((t) => { setCapture(''); set(t) })
            }}>
              <input type="text" aria-label="A thought or commitment to park" value={capture} onChange={(e) => setCapture(e.target.value)}
                placeholder="A thought or commitment…" />
              <button className="btn-quiet" disabled={!capture.trim()}>Park it</button>
            </form>
            {today.captures.length > 0 && <ul className="capture-list muted">{today.captures.map((c, k) => <li key={k}>{c}</li>)}</ul>}
            {today.later.length > 0 && <p className="muted small">Moved to tomorrow: {today.later.join(', ')}</p>}
          </Section>
          <Unplaced today={today} set={set} />
        </div>
      </div>
      <div className="workday-end">
        {(today.weekly_due || today.monthly_due) && (
          <p className="muted">Your {today.monthly_due ? 'monthly' : 'weekly'} reflection is due. <a className="text-action" href="#review">Open it</a></p>
        )}
        <AllowPush />
        <button className="btn-quiet" onClick={() => act('evening.started').then(set)}>Evening reflection</button>
      </div>
    </div>
  )
}
