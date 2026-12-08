import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { Block, Today } from '../api/client'

type Intention = Today['intentions'][number]
type Arc = { key: string; kind: string; d: string }
type Pick = { kind: 'day' } | { kind: 'block'; id: string } | { kind: 'task'; id: string } | null

/** "95" -> "1 h 35". Minutes are your attention, never elapsed or agent time. */
const span = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${String(m % 60).padStart(2, '0')}` : ''}`)

const BASIS: Record<string, string> = { yours: 'your estimate', stated: 'as you said', researched: 'sized from your code', default: 'a default estimate' }
const STATE: Record<string, string> = { done: 'done', active: 'now', next: 'next', later: 'later' }
const KIND: Record<string, string> = { commitment: 'commitment', optional: 'tentative', development: 'learning' }
const focus = (b: Block) => b.kind === 'deep' || b.kind === 'development'

/** Draws how intentions bear on each other, as arcs in the gutter right of the leaves. */
function useArcs(today: Today, box: React.RefObject<HTMLDivElement | null>) {
  const [arcs, setArcs] = useState<Arc[]>([])
  useLayoutEffect(() => {
    const root = box.current
    if (!root) return
    const measure = () => {
      const r = root.getBoundingClientRect()
      const at = (id: string) => root.querySelector(`[data-leaf="${id}"]`)?.getBoundingClientRect()
      const out: Arc[] = []
      const gutter = parseFloat(getComputedStyle(root).paddingRight) || 0
      today.relations.forEach((rel, n) => {
        const a = at(rel.source_id), b = at(rel.target_id)
        if (!a || !b) return
        const x1 = a.right - r.left, y1 = a.top - r.top + a.height / 2 + 4
        const x2 = b.right - r.left, y2 = b.top - r.top + b.height / 2 - 4
        const bulge = Math.max(8, Math.min(gutter - 6, 16 + (n % 3) * 7))
        out.push({ key: `${rel.kind}-${rel.source_id}-${rel.target_id}`, kind: rel.kind, d: `M${x1},${y1} C${x1 + bulge},${y1} ${x2 + bulge},${y2} ${x2 + 3},${y2}` })
      })
      setArcs(out)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(root)
    return () => ro.disconnect()
  }, [today, box])
  return arcs
}

/** The day as a tree: today → blocks → tasks. Each node is just its title;
 *  tapping one opens everything about it. Arcs show what informs what. */
export function PlanTree({ today, editable = false, onUse, action }: {
  today: Today
  editable?: boolean
  onUse?: (i: Intention, minutes: number) => void
  action?: (b: Block, close: () => void) => React.ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const arcs = useArcs(today, box)
  const [pick, setPick] = useState<Pick>(null)
  const byId = new Map(today.intentions.map(i => [i.id, i]))
  const f = today.forecast
  const work = today.blocks.filter(focus)
  const total = f ? f.need_min : today.blocks.reduce((sum, b) => sum + b.minutes, 0)
  const ordinal = (b: Block) => work.indexOf(b) + 1
  const label = (i: Intention) => i.label || i.title
  const close = () => setPick(null)

  const task = (i: Intention, windowed: boolean) => (
    <li key={i.id} className={`branch ${windowed ? 'windowed' : ''}`}>
      <button data-leaf={i.id} title={i.title} onClick={() => setPick({ kind: 'task', id: i.id })}
        className={`node leaf ${i.origin === 'you' ? 'yours' : 'proposed'} ${i.deferred ? 'dropped' : ''}`}>
        {label(i)}
      </button>
    </li>
  )

  return (
    <div className="tree-wrap"><div ref={box} className={`tree ${arcs.length ? 'has-arcs' : ''}`}>
      <svg aria-hidden="true" className="tree-arcs">
        <defs>
          <marker id="arc-head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#6f8a6c" /></marker>
          <marker id="arc-head-after" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#a8813f" /></marker>
        </defs>
        {arcs.map(a => <path key={a.key} d={a.d} className={a.kind === 'informs' ? 'arc informs' : 'arc after'} markerEnd={`url(#${a.kind === 'informs' ? 'arc-head' : 'arc-head-after'})`} />)}
      </svg>
      <button className={`node root ${today.blocks.length ? 'has-kids' : ''}`} onClick={() => setPick({ kind: 'day' })}>
        Today <span>{span(total)}</span>
      </button>
      <ol className="tree-kids" aria-label="Blocks, in order">
        {today.blocks.map(b => {
          const items = b.item_ids.map(id => byId.get(id)).filter((i): i is Intention => !!i)
          const windows = b.window_ids.map(id => byId.get(id)).filter((i): i is Intention => !!i)
          const leaves = items.length + windows.length
          // A block of one task is drawn as that task: one node, numbered, not a block with a single child.
          if (focus(b) && items.length === 1 && windows.length === 0) {
            const i = items[0]
            return (
              <li key={b.block_id} className="branch">
                <button data-leaf={i.id} title={i.title} onClick={() => setPick({ kind: 'task', id: i.id })}
                  className={`node block solo ${b.state} ${i.origin === 'you' ? 'yours' : 'proposed'} ${i.deferred ? 'dropped' : ''}`}>
                  <span className="ordinal" aria-hidden="true">{ordinal(b)}</span>
                  <span>{label(i)}</span>
                </button>
              </li>
            )
          }
          return (
            <li key={b.block_id} className="branch">
              <button className={`node block ${b.state} ${focus(b) ? '' : 'minor'} ${leaves ? 'has-kids' : ''}`}
                onClick={() => setPick({ kind: 'block', id: b.block_id })}>
                <span className="ordinal" aria-hidden="true">{focus(b) ? ordinal(b) : b.kind === 'dispatch' ? '↯' : '≡'}</span>
                <span>{b.title}</span>
              </button>
              {leaves > 0 && (
                <ol className="tree-kids" aria-label={`In ${b.title}`}>
                  {items.map(i => task(i, false))}
                  {windows.map(i => task(i, true))}
                </ol>
              )}
            </li>
          )
        })}
      </ol>
      {arcs.length > 0 && (
        <p className="tree-legend muted"><span className="swatch informs" /> informs <span className="swatch after" /> comes after</p>
      )}
    </div>
    <Popup pick={pick} close={close}>
      {pick?.kind === 'day' && <DayDetails today={today} total={total} work={work.length} />}
      {pick?.kind === 'block' && (() => {
        const b = today.blocks.find(x => x.block_id === pick.id)
        return b && <BlockDetails b={b} n={focus(b) ? ordinal(b) : null} byId={byId} label={label}
          open={id => setPick({ kind: 'task', id })} action={action?.(b, close)} accepted={today.accepted} />
      })()}
      {pick?.kind === 'task' && (() => {
        const i = byId.get(pick.id)
        const b = today.blocks.find(x => x.item_ids.includes(pick.id) || x.window_ids.includes(pick.id))
        const solo = b && b.item_ids.length + b.window_ids.length === 1
        return i && <TaskDetails i={i} block={b} n={b && focus(b) ? ordinal(b) : null} editable={editable} onUse={onUse}
          openBlock={b ? () => setPick({ kind: 'block', id: b.block_id }) : undefined} close={close}
          action={b && solo ? action?.(b, close) : undefined} />
      })()}
    </Popup>
    </div>
  )
}

/** A modal: Escape, the close button or a tap outside it closes it. */
function Popup({ pick, close, children }: { pick: Pick; close: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (pick && !d.open) d.showModal()
    if (!pick && d.open) d.close()
  }, [pick])
  return (
    <dialog ref={ref} className="popup" onClose={close} onClick={e => { if (e.target === ref.current) close() }}>
      {pick && <div className="popup-body">
        <button className="popup-close" aria-label="Close" onClick={close}>✕</button>
        {children}
      </div>}
    </dialog>
  )
}

function List({ title, items, mark }: { title: string; items: string[]; mark: 'done' | 'involves' }) {
  if (!items.length) return null
  return <section className="pop-part"><h3>{title}</h3><ul className={`twigs ${mark}`}>{items.map(x => <li key={x}>{x}</li>)}</ul></section>
}

function TaskDetails({ i, block, n, editable, onUse, openBlock, close, action }: {
  i: Intention; block?: Block; n: number | null; editable: boolean
  onUse?: (i: Intention, minutes: number) => void; openBlock?: () => void; close: () => void; action?: React.ReactNode
}) {
  const found = i.research
  const read = found?.confidence === 'read'
  const windowed = block?.window_ids.includes(i.id) ?? false
  // Your number stands, but say so when the code points to something much larger.
  const larger = found?.est_min && (i.est_basis === 'yours' || i.est_basis === 'stated') && found.est_min >= i.est_min * 1.5 ? found.est_min : null
  const edit = () => {
    close()
    const card = document.getElementById(`card-${i.id}`)
    card?.scrollIntoView({ block: 'center' })
    card?.querySelector<HTMLElement>('button, input')?.focus({ preventScroll: true })
  }
  const tags = [found?.project, KIND[i.kind], i.deferred && 'moved to tomorrow', i.efficient && 'efficient mode'].filter((t): t is string => !!t)
  return (
    <>
      {block && (block.item_ids.length + block.window_ids.length > 1
        ? <button className="pop-crumb" onClick={openBlock}>{n ? `Block ${n} · ` : ''}{block.title}</button>
        : <p className="pop-crumb static">{n ? `Block ${n}` : 'Task'}{block.why ? ` · ${block.why}` : ''}</p>)}
      <h2>{i.title}</h2>
      {tags.length > 0 && <p className="pop-tags">{tags.map(t => <span key={t} className="tag">{t}</span>)}</p>}
      <p className="pop-min">
        {windowed ? <><strong>While agents work</strong> <span className="muted">studied in this block’s agent windows; no time of its own</span></>
          : <><strong>{span(i.est_min)}</strong> <span className="muted">of your attention · {i.est_basis === 'researched' && !read ? 'estimated from your words' : BASIS[i.est_basis]}</span></>}
      </p>
      {found?.est_why && <p className="pop-why">{found.est_why}</p>}
      {larger && (
        <p className="pop-why warn">Your code points to about {span(larger)}.
          {editable && onUse && <button className="btn-quiet small" onClick={() => onUse(i, larger)}>Use {larger} min</button>}
        </p>
      )}
      <List title="Done when" items={i.checks} mark="done" />
      <List title="Also involves (you didn’t say)" items={found?.involves ?? []} mark="involves" />
      {i.relates.length > 0 && (
        <section className="pop-part"><h3>Related</h3><ul className="twigs plain">{i.relates.map(x => <li key={x}>{x}</li>)}</ul></section>
      )}
      {found && (
        <section className="pop-part"><h3>{read ? 'Read in your code' : 'Sized from what you said'}</h3>
          {read && found.looked_at.length > 0 ? <ul className="files">{found.looked_at.map(p => <li key={p}><code>{p}</code></li>)}</ul>
            : <p className="muted">No code was read for this one.</p>}
        </section>
      )}
      {i.quote && <section className="pop-part"><h3>From what you said</h3><q className="pop-quote">{i.quote}</q></section>}
      {(action || editable) && <div className="actions">{action}{editable && <button className="btn-quiet" onClick={edit}>Edit this intention</button>}</div>}
    </>
  )
}

function BlockDetails({ b, n, byId, label, open, action, accepted }: {
  b: Block; n: number | null; byId: Map<string, Intention>; label: (i: Intention) => string
  open: (id: string) => void; action?: React.ReactNode; accepted: boolean
}) {
  const tasks = (ids: string[]) => ids.map(id => byId.get(id)).filter((i): i is Intention => !!i)
  const items = tasks(b.item_ids), windows = tasks(b.window_ids)
  return (
    <>
      <p className="pop-crumb static">{n ? `Block ${n}` : b.kind === 'dispatch' ? 'Dispatch' : 'Batch'}{accepted ? ` · ${b.outcome ?? STATE[b.state]}` : ''}</p>
      <h2>{b.title}</h2>
      <p className="pop-min"><strong>{span(b.minutes)}</strong> <span className="muted">of your attention{b.kind === 'development' ? ' · learning' : ''}</span></p>
      {b.why && <p className="pop-why">{b.why}</p>}
      {!n && b.lines.length > 0 && <p className="pop-why">{b.lines.join(' ')}</p>}
      {items.length > 0 && (
        <section className="pop-part"><h3>{items.length > 1 ? 'In order' : 'Task'}</h3>
          <ol className="pop-tasks">{items.map(i => <li key={i.id}><button className="text-action" onClick={() => open(i.id)}>{label(i)}</button> <span className="muted">{span(i.est_min)}</span></li>)}</ol>
        </section>
      )}
      {windows.length > 0 && (
        <section className="pop-part"><h3>While agents work</h3>
          <ul className="pop-tasks">{windows.map(i => <li key={i.id}><button className="text-action" onClick={() => open(i.id)}>{label(i)}</button></li>)}</ul>
        </section>
      )}
      {b.threads.length > 0 && <p className="pop-why">Threads: {b.threads.join(', ')}</p>}
      {action && <div className="actions">{action}</div>}
    </>
  )
}

function DayDetails({ today, total, work }: { today: Today; total: number; work: number }) {
  const f = today.forecast
  return (
    <>
      <p className="pop-crumb static">Today</p>
      <h2>{span(total)} of your attention</h2>
      <p className="pop-min"><span className="muted">in {work} {work === 1 ? 'block' : 'blocks'}, plus batch and switching time</span></p>
      {f && (
        <p className="pop-why">{f.over_min > 0 ? `${span(f.over_min)} more than the ${span(f.usable_min)} you have usable.` : `Fits, with ${span(-f.over_min)} to spare of ${span(f.usable_min)} usable.`}
          {f.confidence !== 'firm' && ' Provisional:'} {f.confidence !== 'firm' && f.reasons.join(' ')}</p>
      )}
      {today.plan_note && <p className="pop-why">{today.plan_note}</p>}
      {f && f.concessions.length > 0 && <List title="To make it fit" items={f.concessions.map(c => c.text)} mark="done" />}
    </>
  )
}
