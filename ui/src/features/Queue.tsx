import { useState } from 'react'
import { act, type Today } from '../api/client'
import { DEMAND, span } from './format'
import { Popup } from './shared'

export type Item = Today['queue'][number]
export type Found = Today['found'][number]
type Change = Today['changes'][number]

const NEEDS: Record<string, string> = {
  confirm: 'Approve', review: 'Review', judgment: 'Decide', learn: 'Learn first', external: 'Someone else', unassessed: 'Reading…',
}
const FIELD: Record<string, string> = { scope: 'Scope', done_when: 'Done when', estimate: 'Time' }
const KIND: Record<string, string> = { task: 'task', decision: 'decision', dependency: 'comes first', risk: 'risk' }

const ago = (iso: string) => {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : `${Math.floor(m / 60)} h ago`
}

/** Agent sessions whose latest reply needs you. During a focus block it stays
 *  folded: everything waiting is accounted for, so there is no reason to look. */
export function NeedsYou({ today, set, focused }: { today: Today; set: (t: Today) => void; focused: boolean }) {
  const [open, setOpen] = useState<string | null>(null)
  const [shown, setShown] = useState(false)
  const items = today.queue
  const item = items.find(x => x.session_id === open)
  if (!items.length) return null
  const total = items.reduce((s, x) => s + x.minutes, 0)
  const folded = focused && !shown
  return (
    <section className="space-y-3">
      <header className="inbox-heading"><h2>Needs you</h2>
        <span className="inbox-count">{items.length} {items.length === 1 ? 'request' : 'requests'}{total > 0 && ` · ~${span(total)}`}</span>
      </header>
      {folded ? (
        <p className="muted">All accounted for while you focus.{' '}
          <button className="text-action" onClick={() => setShown(true)}>Show them</button></p>
      ) : (
        <ul className="queue">
          {items.map(x => (
            <li key={x.session_id}>
              <button className={`queue-row ${x.urgency} ${x.needs}`} onClick={() => setOpen(x.session_id)}>
                <span className="queue-kind">{(x.demand && DEMAND[x.demand]) ?? NEEDS[x.needs] ?? x.needs}</span>
                <span className="queue-ask">{x.ask}</span>
                <span className="queue-meta">{x.thread}{x.minutes ? ` · ${span(x.minutes)}` : ''}{x.agent_waiting ? ' · agent waiting' : ''}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <Popup open={!!item} close={() => setOpen(null)} label="Agent request">
        {item && <QueueDetails x={item} done={() => act('queue.cleared', { session_id: item.session_id }).then(t => { setOpen(null); set(t) })} />}
      </Popup>
    </section>
  )
}

function QueueDetails({ x, done }: { x: Item; done: () => void }) {
  return (
    <>
      <p className="pop-crumb static">{x.thread} · {ago(x.since)}</p>
      <h2>{x.ask}</h2>
      <p className="pop-tags">
        <span className="tag">{(x.demand && DEMAND[x.demand]) ?? NEEDS[x.needs] ?? x.needs}</span>
        {x.consequential && <span className="tag warn">consequential</span>}
        {x.urgency === 'high' && <span className="tag warn">urgent</span>}
        {x.agent_waiting && <span className="tag">agent waiting on you</span>}
        {x.mode === 'growth' && <span className="tag">worth reasoning through</span>}
        {x.serves_title && <span className="tag">for {x.serves_title}</span>}
      </p>
      {x.needs !== 'unassessed' && (
        <p className="pop-min"><strong>{span(x.minutes)}</strong> <span className="muted">of your attention · {x.effort === 'high' ? 'needs real thought' : 'light'}</span></p>
      )}
      {x.placed_in && <p className="pop-why">Planned in <strong>{x.placed_in}</strong>{x.context ? ` · ${x.context}` : ''}</p>}
      {x.primer && (
        <section className="pop-part think"><h3>{x.concept ? `First, ${x.concept}` : 'Understand this first'}</h3><p>{x.primer}</p></section>
      )}
      {x.question && (
        <section className="pop-part think"><h3>Before you read the agent’s answer</h3><p>{x.question}</p></section>
      )}
      {x.gap_question && <section className="pop-part"><h3>Check yourself</h3><p>{x.gap_question}</p></section>}
      {x.better_question && <section className="pop-part"><h3>A sharper next prompt</h3><p>{x.better_question}</p></section>}
      {x.knowledge && !x.primer && <section className="pop-part"><h3>Helpful to know</h3><p>{x.knowledge}</p></section>}
      {x.summary && <section className="pop-part"><h3>Where this thread stands</h3><p>{x.summary}</p></section>}
      {(x.faculty || x.faculties.length > 0) && <p className="pop-why">Exercises: {x.faculty ?? x.faculties.join(', ')}</p>}
      {x.artifacts.length > 0 && <p className="pop-why">About: {x.artifacts.map(a => <code key={a}>{a} </code>)}</p>}
      <p className="pop-why"><code>{x.root}</code></p>
      <div className="actions"><button className="btn-quiet" onClick={done}>Handled</button></div>
      {x.request_id && x.needs !== 'unassessed' && <Worth x={x} />}
    </>
  )
}

/** Changes agents propose to your intentions. Nothing changes until you accept. */
export function Changes({ today, set }: { today: Today; set: (t: Today) => void }) {
  if (!today.changes.length) return null
  const decide = (c: Change, type: 'change.accepted' | 'change.dismissed') => act(type, { proposal_id: c.id }).then(set)
  return (
    <section className="space-y-3">
      <h2>Agents suggest changing your plan</h2>
      <ul className="changes">
        {today.changes.map(c => (
          <li key={c.id} className="card proposed">
            <p className="change-head"><strong>{c.candidate_title}</strong> <span className="tag">{FIELD[c.field] ?? c.field}</span></p>
            <p>{c.proposed}</p>
            <p className="muted small">{c.why}{c.thread ? ` · from ${c.thread}` : ''}</p>
            <div className="actions">
              <button className="btn" onClick={() => decide(c, 'change.accepted')}>Accept</button>
              <button className="btn-quiet" onClick={() => decide(c, 'change.dismissed')}>Keep mine</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Work agents found that belongs to none of today's intentions. */
export function Unplaced({ today, set }: { today: Today; set: (t: Today) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  const items = today.found.filter(x => x.status === 'open')
  const x = today.found.find(f => f.id === open)
  if (!items.length) return null
  return (
    <section className="space-y-3">
        <h2>Agents found</h2>
      <ul className="queue">
        {items.map(f => (
          <li key={f.id}><button className="queue-row found" onClick={() => setOpen(f.id)}>
            <span className="queue-kind">{KIND[f.kind] ?? f.kind}</span><span className="queue-ask">{f.title}</span>
            <span className="queue-meta">{f.thread} · {span(f.minutes)}</span>
          </button></li>
        ))}
      </ul>
      <Popup open={!!x} close={() => setOpen(null)} label="Work found by an agent">
        {x && <FoundDetails x={x} under={null} close={() => setOpen(null)} onAct={(type, fields) => act(type, fields).then(set)} />}
      </Popup>
    </section>
  )
}

export function FoundDetails({ x, under, openUnder, onAct, close }: {
  x: Found; under: string | null; openUnder?: () => void; close: () => void
  onAct?: (type: string, fields: Record<string, unknown>) => Promise<unknown>
}) {
  const settle = (status: 'done' | 'not_real') => onAct?.('work.settled', { item_id: x.id, status }).then(close)
  return (
    <>
      {under ? <button className="pop-crumb" onClick={openUnder}>Under {under}</button> : <p className="pop-crumb static">Not under any of today’s intentions</p>}
      <h2>{x.title}</h2>
      <p className="pop-tags"><span className="tag">{KIND[x.kind] ?? x.kind}</span><span className="tag">found by an agent</span>
        {x.status === 'done' && <span className="tag">done</span>}</p>
      <p className="pop-min"><strong>{span(x.minutes)}</strong> <span className="muted">of your attention</span></p>
      <p className="pop-why">{x.why}</p>
      <p className="pop-why">From {x.thread}</p>
      {onAct && x.status === 'open' && (
        <div className="actions">
          <button className="btn-quiet" onClick={() => settle('done')}>Done</button>
          <button className="btn-quiet" onClick={() => settle('not_real')}>Not real work</button>
        </div>
      )}
    </>
  )
}

/** Your label on the reading: these score the ranking, and raise its bar. */
function Worth({ x }: { x: Item }) {
  const [said, setSaid] = useState<boolean | null>(null)
  const rate = (worth: boolean) => act('opportunity.rated', { session_id: x.session_id, request_id: x.request_id, worth }).then(() => setSaid(worth))
  return (
    <p className="worth muted small">
      Worth reasoning through yourself?{' '}
      <button className={`text-action${said === true ? ' on' : ''}`} onClick={() => void rate(true)}>Yes</button>{' · '}
      <button className={`text-action${said === false ? ' on' : ''}`} onClick={() => void rate(false)}>No</button>
      {said !== null && ' · thanks, noted'}
    </p>
  )
}
