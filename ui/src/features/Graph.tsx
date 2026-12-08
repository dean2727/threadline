import { useLayoutEffect, useRef, useState } from 'react'
import { act, newId, type Today } from '../api/client'
import { PlanTree } from './PlanTree'
import { Changes } from './Queue'
import type { Props } from './shared'

type Intention = Today['intentions'][number]
type Group = { candidate_id: string; title: string; kind: string; checks: string[]; est_min?: number | null }
type Line = { x1: number; y1: number; x2: number; y2: number; key: string }

const asGroup = (i: Intention): Group => ({ candidate_id: i.id, title: i.title, kind: i.kind, checks: i.checks, est_min: null })
const KIND_LABEL: Record<string, string> = { intention: 'intention', commitment: 'commitment', optional: 'tentative', development: 'learning' }

/** Every grouping correction sends the whole grouping: authoritative, and one fact. */
function regroup(groups: Group[], set: Props['set']) {
  return act('grouping.set', { groups }).then(set)
}

/** Outline text <-> groups. A line is an intention; "- " under it is a check;
 *  a leading "?" marks it tentative; "(45m)" at the end sets its estimate. */
function toOutline(intentions: Intention[]): string {
  return intentions.map(i => {
    const est = i.est_basis === 'yours' ? ` (${i.est_min}m)` : ''
    return `${i.kind === 'optional' ? '? ' : ''}${i.title}${est}\n` + i.checks.map(c => `  - ${c}\n`).join('')
  }).join('')
}

function fromOutline(text: string, intentions: Intention[]): Group[] {
  const groups: Group[] = []
  const byTitle = new Map(intentions.map(i => [i.title.toLowerCase(), i]))
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (!line) continue
    if (/^[-•*]\s*/.test(line) && groups.length) { groups[groups.length - 1].checks.push(line.replace(/^[-•*]\s*/, '')); continue }
    let title = line.replace(/^[-•*]\s*/, '')
    const tentative = title.startsWith('?')
    title = title.replace(/^\?\s*/, '')
    const est = title.match(/\((\d+)\s*m(in)?\)\s*$/i)
    title = title.replace(/\((\d+)\s*m(in)?\)\s*$/i, '').trim()
    const existing = byTitle.get(title.toLowerCase())
    const kind = tentative ? 'optional' : existing && existing.kind !== 'optional' ? existing.kind : 'intention'
    groups.push({ candidate_id: existing?.id ?? newId(), title, kind, checks: [], est_min: est ? Number(est[1]) : null })
  }
  return groups
}

function useConnectors(today: Today, box: React.RefObject<HTMLDivElement | null>) {
  const [lines, setLines] = useState<Line[]>([])
  useLayoutEffect(() => {
    const root = box.current
    if (!root) return
    const measure = () => {
      const r = root.getBoundingClientRect()
      const out: Line[] = []
      for (const i of today.intentions) for (const ln of i.links) {
        const a = root.querySelector(`[data-node="${ln.target_id}"]`)?.getBoundingClientRect()
        const b = root.querySelector(`[data-node="${i.id}"]`)?.getBoundingClientRect()
        if (a && b) out.push({ x1: a.right - r.left, y1: a.top + 24 - r.top, x2: b.left - r.left, y2: b.top + 24 - r.top, key: `${i.id}-${ln.target_id}` })
      }
      setLines(out)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(root)
    return () => ro.disconnect()
  }, [today, box])
  return lines
}

export function Graph({ today, set, onAdd }: Props & { onAdd: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  const lines = useConnectors(today, box)
  const [outline, setOutline] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const intentions = today.intentions
  const parsing = today.analysis.pending.includes('intent_parser')
  const reading = today.analysis.pending.includes('day_planner')
  const sized = today.planned || intentions.some(i => i.research)
  const f = today.forecast
  const groups = intentions.map(asGroup)
  const run = async (p: Promise<unknown>) => { setBusy(true); try { await p } finally { setBusy(false) } }
  const update = (next: Group[]) => run(regroup(next, set))
  const accept = () => run(act('plan.accepted', { plan_id: today.plan_id, candidate_ids: intentions.map(i => i.id) }).then(set))
  const read = () => run(act('planning.requested').then(set))
  const suggestions = today.suggestions.filter(g => g.status !== 'dismissed')
  // Cards are drawn context by context: intentions that share one sit together.
  const byId = new Map(intentions.map(i => [i.id, i]))
  const clusters = today.contexts
    .map(c => ({ name: c.name, items: c.ids.map(id => byId.get(id)).filter((i): i is Intention => !!i) }))
    .filter(c => c.items.length > 0)
  const drawn = new Set(clusters.flatMap(c => c.items.map(i => i.id)))
  for (const i of intentions) if (!drawn.has(i.id)) clusters.push({ name: null, items: [i] })
  const visual = clusters.flatMap(c => c.items)
  const names = [...new Set(intentions.map(i => i.context).filter((c): c is string => !!c))]
  const card = (i: Intention) => (
    <Card key={i.id} i={i} n={visual.indexOf(i)} above={visual[visual.indexOf(i) - 1]} groups={groups} names={names}
      update={update} busy={busy} today={today} set={set} />
  )
  const showEarlier = today.unfinished.length > 0

  return (
    <div className="graph">
      <div className="graph-heading">
        <div>
          <div className="chapter"><span aria-hidden="true">☀</span>Morning intentions</div>
          <h1>Your attention graph</h1>
        </div>
        <button className="btn-quiet" onClick={onAdd}>Add something you forgot</button>
      </div>

      {parsing && intentions.length === 0 && <p role="status" className="context-line">Reading what you said…</p>}

      {intentions.length > 0 && (
        <p role="status" className="planning">
          {reading ? <><span className="pulse" aria-hidden="true" />Claude is reading your code to size these: what each involves, what done means, how long. About a minute.</>
            : today.analysis.failed.includes('day_planner') ? <>Reading your code didn’t finish this time. <button className="text-action" disabled={busy} onClick={read}>Try again</button></>
            : sized ? <>Sized by reading your code. Anything you set yourself stands. <button className="text-action" disabled={busy} onClick={read}>Read it again</button></>
            : !today.llm_configured ? <>Basic mode: nothing has read your code, so minutes are defaults. Sign in to Claude Code on this Mac and it will.</>
            : !parsing ? <><button className="btn-quiet" disabled={busy} onClick={read}>Size these from my code</button> Claude reads the repositories these are about, then proposes done criteria, minutes and blocks.</>
            : null}
        </p>
      )}
      {today.plan_note && intentions.length > 0 && <div className="notice" role="note">{today.plan_note}</div>}

      {today.blocks.length > 0 && !f?.needs_choice && intentions.length > 0 && (
        <section aria-labelledby="plan-h" className="plan-section">
          <div className="grouping-head">
            <h2 id="plan-h">Proposed day</h2>
            <span className="state proposed-state">{today.planned ? 'blocks formed from your code' : 'blocks formed from your words'}</span>
          </div>
          <Changes today={today} set={set} />
          <PlanTree today={today} editable onUse={(i, minutes) => run(act('candidate.edited', { candidate_id: i.id, est_min: minutes }).then(set))}
            onAct={(type, fields) => act(type, fields).then(set)} />
        </section>
      )}

      {f && intentions.length > 0 && (
        <section aria-labelledby="fit-h" className={`card capacity ${f.confidence === 'firm' ? 'yours' : 'proposed'}`}>
          <h2 id="fit-h" className="label">Does the day fit?</h2>
          {f.confidence === 'firm' ? (
            <p className="verdict">{f.over_min > 0 ? `Over by ${f.over_min} min.` : `Fits, with about ${-f.over_min} min to spare.`}
              <span className="muted"> {f.need_min} min of your attention against {f.usable_min} usable.</span></p>
          ) : (
            <>
              <p className="verdict">Not enough to judge yet.</p>
              <ul className="muted reasons">{f.reasons.map(r => <li key={r}>{r}</li>)}</ul>
              <p className="muted">As it stands: about {f.need_min} min of your attention against {f.usable_min} usable.</p>
            </>
          )}
          {f.needs_choice && (
            <div>
              <p><strong>It doesn’t fit. Which intention should be protected?</strong></p>
              <div className="actions">{intentions.filter(i => i.kind !== 'commitment').map(i => (
                <button key={i.id} className="btn-quiet" onClick={() => act('protection.chosen', { candidate_id: i.id }).then(set)}>{i.title}</button>
              ))}</div>
            </div>
          )}
          {f.concessions.length > 0 && <ul className="reasons">{f.concessions.map((c, k) => <li key={k}>{c.text}</li>)}</ul>}
        </section>
      )}

      {today.blocks.length > 0 && !f?.needs_choice && intentions.length > 0 && (
        <div className="actions accept-row">
          <button className="btn" onClick={accept} disabled={busy || parsing}>
            {today.grouping_reviewed ? 'Accept the plan' : 'Accept the plan as proposed'}{f && f.concessions.length > 0 ? ' and its concessions' : ''}
          </button>
          {reading ? <span className="muted">Still reading your code. You can wait for it, or accept now.</span>
            : !today.grouping_reviewed && <span className="muted">You can accept now; confirming the intentions below first gives a real capacity check.</span>}
        </div>
      )}

      {intentions.length > 0 && (
        <section aria-labelledby="grouping-h" className="grouping">
          <div className="grouping-head">
            <h2 id="grouping-h">{today.grouping_reviewed ? 'Your intentions' : 'Adjust the intentions'}</h2>
            <span className={today.grouping_reviewed ? 'state yours-state' : 'state proposed-state'}>
              {today.grouping_reviewed ? 'confirmed by you' : 'not yet confirmed'}
            </span>
          </div>
          {today.needs_review && (
            <div className="notice" role="note">
              <strong>Check how I split what you said.</strong> {today.review_note}
              {today.basic && ' Basic mode groups by spoken cues, so details may sit under the wrong intention.'}
            </div>
          )}
          {!today.needs_review && !today.grouping_reviewed && (
            <p className="context-line">Each card is one intention; the lines under it say what done means and take no time of their own.</p>
          )}

          {outline !== null ? (
            <div className="outline">
              <label className="field-label" htmlFor="outline">
                One intention per line. Indent with “- ” for what done means. Start a line with “?” if it’s tentative. Add “(45m)” for an estimate.
              </label>
              <textarea id="outline" className="journal-input mono" rows={Math.max(6, outline.split('\n').length + 1)}
                value={outline} onChange={e => setOutline(e.target.value)} />
              <div className="actions">
                <button className="btn" disabled={busy || !outline.trim()}
                  onClick={() => run(regroup(fromOutline(outline, intentions), set)).then(() => setOutline(null))}>Use this grouping</button>
                <button className="text-action" onClick={() => setOutline(null)}>Cancel</button>
              </div>
            </div>
          ) : (
            <div ref={box} className={showEarlier ? 'graph-columns' : 'graph-single'}>
              {showEarlier && (
                <svg aria-hidden="true" className="connectors">
                  {lines.map(l => <path key={l.key} className="reveal-3" fill="none" stroke="#8fa08b" strokeDasharray="4 3"
                    d={`M${l.x1},${l.y1} C${(l.x1 + l.x2) / 2},${l.y1} ${(l.x1 + l.x2) / 2},${l.y2} ${l.x2},${l.y2}`} />)}
                </svg>
              )}
              {showEarlier && (
                <div className="lane">
                  <div className="label">Earlier, unfinished</div>
                  {today.unfinished.map(o => (
                    <div key={o.id} data-node={o.id} className={`card earlier ${o.decision === 'drop' ? 'dropped' : ''}`}>
                      <div className="card-title">{o.title}</div>
                      {o.resume_note && <div className="muted">resume: {o.resume_note}</div>}
                      {!o.linked && o.decision !== 'drop' && (
                        <button className="text-action" onClick={() => act('carryover.decided', { objective_id: o.id, decision: 'drop' }).then(set)}>Let it go</button>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <ol className="lane cards" aria-label="Intentions">
                {clusters.map(c => c.items.length === 1 ? card(c.items[0]) : (
                  <li key={c.items[0].id} className="context-group reveal-1">
                    <div className="context-head">
                      <span className="label">Shared context</span>
                      <strong>{c.name ?? 'Related work'}</strong>
                      <span className="muted">planned as one block, so you load this context once</span>
                    </div>
                    <ol className="lane cards" aria-label={`Intentions in ${c.name ?? 'this context'}`}>{c.items.map(card)}</ol>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {outline === null && (
            <div className="actions">
              {!today.grouping_reviewed && <button className="btn" disabled={busy || parsing} onClick={() => update(groups)}>Looks right</button>}
              <button className="btn-quiet" disabled={busy} onClick={() => setOutline(toOutline(intentions))}>Edit as outline</button>
            </div>
          )}
          <details className="aside-note">
            <summary>What you said</summary>
            {today.transcripts.map(t => <p key={t.submission_id} className="transcript">“{t.text}”</p>)}
          </details>
        </section>
      )}

      {suggestions.length > 0 && (
        <section aria-labelledby="sugg-h" className="reveal-3">
          <h2 id="sugg-h" className="label">Suggested additions</h2>
          <ul className="suggestions">
            {suggestions.map(g => (
              <li key={g.id} className={`card ${g.status === 'accepted' ? 'yours' : 'proposed'}`}>
                <div><strong>{g.text}</strong>{g.minutes > 0 && <span className="tag">+{g.minutes} min</span>}</div>
                <div className="muted">{g.why}</div>
                {g.status === 'proposed' && <div className="actions">
                  <button className="btn-quiet" onClick={() => act('suggestion.accepted', { suggestion_id: g.id }).then(set)}>Add</button>
                  <button className="text-action" onClick={() => act('suggestion.dismissed', { suggestion_id: g.id }).then(set)}>No thanks</button>
                </div>}
              </li>
            ))}
          </ul>
        </section>
      )}

    </div>
  )
}

const RELATION: Record<string, string> = { informs: 'informs', depends_on: 'comes after' }

function Card({ i, n, above, groups, names, update, busy, today, set }: {
  i: Intention; n: number; above?: Intention; groups: Group[]; names: string[]; update: (g: Group[]) => Promise<unknown>; busy: boolean
} & Props) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(i.title)
  const [newCheck, setNewCheck] = useState('')
  const [est, setEst] = useState(i.est_basis === 'yours' ? String(i.est_min) : '')
  const idx = groups.findIndex(g => g.candidate_id === i.id)
  const [naming, setNaming] = useState(false)
  const [contextName, setContextName] = useState('')
  const [relKind, setRelKind] = useState('informs')
  const [relTarget, setRelTarget] = useState('')
  const relations = today.relations.filter(r => r.source_id === i.id)
  const others = today.intentions.filter(o => o.id !== i.id)
  const setContext = (context: string | null) => act('context.set', { candidate_id: i.id, context }).then(set)
  const withMe = (change: Partial<Group>) => groups.map(g => (g.candidate_id === i.id ? { ...g, ...change } : g))

  const splitOut = (k: number) => {
    const check = i.checks[k]
    const next = withMe({ checks: i.checks.filter((_, j) => j !== k) })
    next.splice(idx + 1, 0, { candidate_id: newId(), title: check, kind: 'intention', checks: [] })
    return update(next)
  }
  const mergeUp = () => {
    const prev = groups.find(g => g.candidate_id === above?.id)
    if (!prev) return
    const merged = { ...prev, checks: [...prev.checks, i.title, ...i.checks] }
    return update(groups.filter(g => g.candidate_id !== i.id).map(g => (g.candidate_id === prev.candidate_id ? merged : g)))
  }
  const tentative = i.kind === 'optional'

  return (
    <li id={`card-${i.id}`} data-node={i.id} style={{ animationDelay: `${n * 140}ms` }}
      className={`card intention reveal-1 ${i.origin === 'you' ? 'yours' : 'proposed'} ${i.deferred ? 'dropped' : ''}`}>
      <div className="card-top">
        {editing ? (
          <form className="title-edit" onSubmit={e => { e.preventDefault(); setEditing(false); update(withMe({ title: title.trim() || i.title })) }}>
            <input type="text" aria-label="Intention title" value={title} autoFocus onChange={e => setTitle(e.target.value)} />
            <button className="btn-quiet" disabled={busy}>Save</button>
          </form>
        ) : (
          <button className="card-title as-text" title="Rename" onClick={() => setEditing(true)}>{i.title}</button>
        )}
        <span className={`tag ${tentative ? 'tentative' : ''}`} title={i.hedge ? `You said “${i.hedge}”` : undefined}>
          {KIND_LABEL[i.kind] ?? i.kind}{i.hedge ? ` · “${i.hedge}”` : ''}
        </span>
      </div>

      {i.checks.length > 0 && (
        <div className="checks reveal-2" style={{ animationDelay: `${300 + n * 140}ms` }}>
          <div className="label">Done when</div>
          <ul>{i.checks.map((c, k) => (
            <li key={k}><span>{c}</span>
              <button className="mini" disabled={busy} aria-label={`Make “${c}” its own intention`} onClick={() => splitOut(k)}>own intention</button>
              <button className="mini" disabled={busy} aria-label={`Remove “${c}”`} onClick={() => update(withMe({ checks: i.checks.filter((_, j) => j !== k) }))}>✕</button>
            </li>))}
          </ul>
        </div>
      )}
      <form className="add-check" onSubmit={e => { e.preventDefault(); if (newCheck.trim()) { update(withMe({ checks: [...i.checks, newCheck.trim()] })); setNewCheck('') } }}>
        <input type="text" aria-label={`Add a check to ${i.title}`} placeholder="Add what done means…" value={newCheck} onChange={e => setNewCheck(e.target.value)} />
      </form>

      {i.links.map(ln => (
        <div key={ln.target_id} className="link-line reveal-3">
          ↖ continues “{ln.title}”{ln.evidence ? <> because you said “{ln.evidence}”</> : <> ({ln.why})</>}
          <button className="text-action" onClick={() => act('link.rejected', { candidate_id: i.id, target_id: ln.target_id }).then(set)}>not the same work</button>
        </div>
      ))}

      {relations.map(r => (
        <div key={`${r.kind}-${r.target_id}`} className="link-line reveal-3">
          <span>{r.kind === 'informs' ? '→ informs' : '↑ comes after'} “{r.target_title}”
            {r.origin === 'you' ? ' (you said so)' : r.evidence ? <> because you said “{r.evidence}”</> : r.why ? `: ${r.why}` : ''}</span>
          <button className="text-action" disabled={busy}
            onClick={() => act('relation.rejected', { source_id: r.source_id, target_id: r.target_id }).then(set)}>not related</button>
        </div>
      ))}
      {i.in_agent_windows && (
        <div className="link-line">◷ Study this while agents work on this context. It takes no time of its own in the plan.</div>
      )}

      <div className="card-foot">
        <form className="estimate" onSubmit={e => { e.preventDefault(); const m = Number(est); if (m > 0) update(withMe({ est_min: m })) }}>
          <label className={i.est_basis === 'default' ? 'est provisional' : 'est'}>
            <input type="number" min={5} step={5} aria-label={`Minutes for ${i.title}`} placeholder={String(i.est_min)} value={est}
              onChange={e => setEst(e.target.value)} />
            min {i.est_basis === 'default' ? <em>default, set yours</em> : i.est_basis === 'stated' ? <em>as you said</em>
              : i.est_basis === 'researched' ? <em title={i.research?.est_why}>from your code</em> : <em>yours</em>}
          </label>
        </form>
        <span className="card-actions">
          {i.quote && <details className="quote"><summary>from what you said</summary><q>{i.quote}</q></details>}
          <button className="text-action" disabled={busy} onClick={() => update(withMe({ kind: tentative ? 'intention' : 'optional' }))}>
            {tentative ? 'not tentative' : 'tentative'}
          </button>
          {above && <button className="text-action" disabled={busy} onClick={mergeUp}>merge into the one above</button>}
          <button className="text-action" disabled={busy} onClick={() => update(groups.filter(g => g.candidate_id !== i.id))}>remove</button>
        </span>
      </div>
      {others.length > 0 && (
        <details className="relate">
          <summary>Context and relationships</summary>
          <div className="relate-row">
            <label>Context
              <select value={naming ? '__new' : i.context ?? ''} disabled={busy} aria-label={`Context for ${i.title}`}
                onChange={e => { const v = e.target.value; if (v === '__new') setNaming(true); else { setNaming(false); void setContext(v || null) } }}>
                <option value="">on its own</option>
                {names.map(name => <option key={name} value={name}>{name}</option>)}
                <option value="__new">a new context…</option>
              </select>
            </label>
            {naming && (
              <form className="relate-row" onSubmit={e => { e.preventDefault(); if (contextName.trim()) void setContext(contextName.trim()).then(() => { setNaming(false); setContextName('') }) }}>
                <input type="text" aria-label="Name the context" placeholder="Name it, then share it with another card" value={contextName} autoFocus
                  onChange={e => setContextName(e.target.value)} />
                <button className="btn-quiet" disabled={busy || !contextName.trim()}>Set</button>
              </form>
            )}
          </div>
          <form className="relate-row" onSubmit={e => { e.preventDefault(); if (relTarget) void act('relation.added', { kind: relKind, source_id: i.id, target_id: relTarget }).then(set).then(() => setRelTarget('')) }}>
            <label>This
              <select value={relKind} aria-label="Kind of relationship" onChange={e => setRelKind(e.target.value)}>
                {Object.entries(RELATION).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
            </label>
            <select value={relTarget} aria-label="The other intention" onChange={e => setRelTarget(e.target.value)}>
              <option value="">choose an intention…</option>
              {others.map(o => <option key={o.id} value={o.id}>{o.title}</option>)}
            </select>
            <button className="btn-quiet" disabled={busy || !relTarget}>Add</button>
          </form>
        </details>
      )}
      {today.protection === i.id && <span className="tag">protected</span>}
    </li>
  )
}
