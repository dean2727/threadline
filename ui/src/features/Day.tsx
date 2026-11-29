import { useState } from 'react'
import { act, type Block } from '../api/client'
import { QuestionField, Section, type Props } from './shared'

const name = (b: Block) => (b.kind === 'dispatch' || b.kind === 'batch' ? b.title : `${b.kind[0].toUpperCase()}${b.kind.slice(1)} · ${b.title}`)

export function Day({ today, set }: Props) {
  const [capture, setCapture] = useState('')
  const active = today.active
  const next = today.blocks.find((b) => b.state === 'next')
  const later = today.blocks.filter((b) => b.state === 'later')
  const done = today.blocks.filter((b) => b.state === 'done')
  const start = (b: Block) => act('block.started', { block_id: b.block_id }).then(set)

  return (
    <div className="space-y-8">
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
              <div className="text-xs text-neutral-500">
                Prompts to other threads are held once with what waiting costs; send again to switch.
                Start a prompt with <code>;;</code> for growth mode, <code>;;r</code> to reveal, <code>;;off</code> to stop.
              </div>
            )}
            <button className="btn" onClick={() => act('checkpoint.opened', { block_id: active.block_id }).then(set)}>Checkpoint</button>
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
          <input type="text" className="flex-1" value={capture} onChange={(e) => setCapture(e.target.value)}
            placeholder="A thought to park, or a commitment: “Sam needs the review by 3”" />
          <button className="btn-quiet" disabled={!capture.trim()}
            onClick={() => act('capture.added', { text: capture }).then((t) => { setCapture(''); set(t) })}>Park it</button>
        </div>
        {today.captures.length > 0 && <ul className="text-sm text-neutral-600">{today.captures.map((c, k) => <li key={k}>· {c}</li>)}</ul>}
      </Section>

      <button className="btn-quiet" onClick={() => act('evening.started').then(set)}>End the day: reflect</button>
    </div>
  )
}

export function Checkpoint({ today, set }: Props) {
  const cp = today.checkpoint!
  const [outcome, setOutcome] = useState<'finished' | 'unfinished'>('finished')
  const [note, setNote] = useState('')
  const questions = cp.question_ids.map((id) => today.questions[id]).filter(Boolean)
  const complete = () =>
    act('checkpoint.completed', { block_id: cp.block_id, outcome, resume_note: outcome === 'unfinished' && note ? note : null }).then(set)
  return (
    <div className="space-y-6">
      <div>
        <div className="label">Checkpoint</div>
        <h1 className="text-2xl font-semibold">{cp.title}</h1>
      </div>
      <div className="flex gap-2">
        {(['finished', 'unfinished'] as const).map((o) => (
          <button key={o} className={outcome === o ? 'btn' : 'btn-quiet'} onClick={() => setOutcome(o)}>{o === 'finished' ? 'Finished' : 'Not finished'}</button>
        ))}
      </div>
      {questions.map((q) => {
        if (q.only_if === 'unfinished') {
          if (outcome !== 'unfinished') return null
          return (
            <div key={q.id} className="space-y-2">
              <div className="text-sm font-medium">{q.text}</div>
              <input type="text" className="w-full" value={note} onChange={(e) => setNote(e.target.value)} placeholder="One line: where to pick up" />
            </div>
          )
        }
        if (q.kind === 'exercise') {
          return (
            <div key={q.id} className="card proposed space-y-2">
              {cp.exercise ? (
                <QuestionField q={{ ...q, text: cp.exercise }} cadence="block" scope={cp.block_id} answer={cp.answers[q.id]} set={set} />
              ) : (
                <p className="text-sm text-neutral-500">{cp.exercise_pending ? 'Writing an exercise from this block…' : 'No exercise for this block.'}</p>
              )}
            </div>
          )
        }
        return <QuestionField key={q.id} q={q} cadence="block" scope={cp.block_id} answer={cp.answers[q.id]} set={set} />
      })}
      <button className="btn" onClick={complete}>Close the block</button>
    </div>
  )
}

export function Evening({ today, set }: Props) {
  const scope = today.workday
  const answers = today.evening_answers
  const low = (id: string) => (answers[id]?.choice ?? 4) <= 1
  return (
    <div className="space-y-6">
      <div>
        <div className="label">End of day</div>
        <h1 className="text-2xl font-semibold">How was today?</h1>
        <p className="text-sm text-neutral-500">Two or three minutes. Skip anything; skips are counted, not judged.</p>
      </div>
      {today.evening_question_ids.map((id) => {
        const q = today.questions[id]
        if (!q) return null
        if (q.only_if === 'fatigue_or_confidence_low' && !(low('daily.fatigue.v1') || low('daily.confidence.v1'))) return null
        return <QuestionField key={id} q={q} cadence="daily" scope={scope} answer={answers[id]} set={set} />
      })}
      <button className="btn" onClick={() => act('day.closed').then(set)}>Close the day</button>
      <p className="text-xs text-neutral-500">Unfinished work carries forward; tomorrow you’ll explain what you wrote above.</p>
    </div>
  )
}
