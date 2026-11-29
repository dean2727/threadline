import { useState } from 'react'
import { act, type Block } from '../api/client'
import { Section, type Props } from './shared'

const name = (b: Block) => (b.kind === 'dispatch' || b.kind === 'batch' ? b.title : `${b.kind[0].toUpperCase()}${b.kind.slice(1)} · ${b.title}`)

export function Day({ today, set }: Props) {
  const [capture, setCapture] = useState('')
  const active = today.active
  const next = today.blocks.find((b) => b.state === 'next')
  const later = today.blocks.filter((b) => b.state === 'later')
  const done = today.blocks.filter((b) => b.state === 'done')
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
          <p className="text-sm text-neutral-500">Between blocks. Take a real break.</p>
        )}
      </Section>

      {next && (
        <Section title="Next">
          <div className="card proposed flex items-center justify-between">
            <div>
              <div className="font-medium">{name(next)}</div>
              <div className="text-xs text-neutral-500">{next.minutes} min · {next.lines.join(' · ')}</div>
            </div>
            {!active && <button className="btn" onClick={() => start(next)}>Start</button>}
          </div>
        </Section>
      )}

      {later.length > 0 && (
        <Section title="Later">
          <ul className="space-y-1 text-sm text-neutral-600">
            {later.map((b) => (
              <li key={b.block_id} className="flex items-center justify-between">
                <span>{name(b)}</span>
                {!active && <button className="text-xs underline" onClick={() => start(b)}>start this instead</button>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {done.length > 0 && (
        <Section title="Done">
          <ul className="text-sm text-neutral-500">{done.map((b) => <li key={b.block_id}>{name(b)} · {b.outcome}</li>)}</ul>
        </Section>
      )}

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
