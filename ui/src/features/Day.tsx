import { useState } from 'react'
import { act, type Block } from '../api/client'
import { PlanTree } from './PlanTree'
import { Section, type Props } from './shared'

const name = (b: Block) => (b.kind === 'dispatch' || b.kind === 'batch' ? b.title : `${b.kind[0].toUpperCase()}${b.kind.slice(1)} · ${b.title}`)

export function Day({ today, set }: Props) {
  const [capture, setCapture] = useState('')
  const active = today.active
  const next = today.blocks.find((b) => b.state === 'next')
  const start = (b: Block) => act('block.started', { block_id: b.block_id }).then(set)

  return (
    <div className="day-sheet space-y-8">
      <h1>Your workday</h1>
      <Section title="Now">
        {active ? (
          <div className="card yours space-y-2">
            <div className="text-xl font-semibold">{name(active)}</div>
            <div className="text-sm text-neutral-600">
              {active.due ? 'Time’s up: wrap up at your next breakpoint.' : `${Math.max(0, active.minutes_left ?? 0)} min left of ${active.minutes}`}
            </div>
            {active.lines.length > 0 && <div className="text-sm text-neutral-500">{active.lines.join(' · ')}</div>}
            {active.threads.length > 0 && <div className="text-xs text-neutral-500">Threads in this block: {active.threads.join(', ')}</div>}
            {(active.kind === 'deep' || active.kind === 'development') && (
              <details className="aside-note"><summary>Focus block shortcuts</summary>
                Prompts to other threads are held once with what waiting costs; send again to switch.
                Start a prompt with <code>;;</code> for growth mode, <code>;;r</code> to reveal, <code>;;off</code> to stop.
              </details>
            )}
            <button className="btn" onClick={() => act('checkpoint.opened', { block_id: active.block_id }).then(set)}>Check in on this block</button>
          </div>
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-neutral-500">Between blocks. Take a real break.</p>
            {next && <div className="actions"><button className="btn" onClick={() => start(next)}>Start {next.title}</button>
              <span className="muted">{next.minutes} min</span></div>}
          </div>
        )}
      </Section>

      <section className="space-y-3 wide">
        <div className="label">The day</div>
        <PlanTree today={today} action={(b, close) => active || (b.state !== 'next' && b.state !== 'later') ? null
          : <button className={b.state === 'next' ? 'btn' : 'btn-quiet'} onClick={() => { close(); void start(b) }}>
            {b.state === 'next' ? 'Start this block' : 'Start this one instead'}</button>} />
      </section>

      <Section title="Capture">
        <div className="flex gap-2">
          <input type="text" aria-label="A thought to park" className="min-w-0 flex-1" value={capture} onChange={(e) => setCapture(e.target.value)}
            placeholder="A thought to park, or a commitment: “Sam needs the review by 3”" />
          <button className="btn-quiet" disabled={!capture.trim()}
            onClick={() => act('capture.added', { text: capture }).then((t) => { setCapture(''); set(t) })}>Park it</button>
        </div>
        {today.captures.length > 0 && <ul className="text-sm text-neutral-600">{today.captures.map((c, k) => <li key={k}>· {c}</li>)}</ul>}
      </Section>

      <button className="btn-quiet" onClick={() => act('evening.started').then(set)}>Evening reflection</button>
    </div>
  )
}
