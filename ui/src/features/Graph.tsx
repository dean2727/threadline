import { useLayoutEffect, useRef, useState } from 'react'
import { act, type Today } from '../api/client'
import type { Props } from './shared'

const KINDS = ['intention', 'commitment', 'optional', 'development'] as const
type Line = { x1: number; y1: number; x2: number; y2: number; key: string }

/** Draws a connector from each intention to the earlier work it continues. */
function useConnectors(today: Today, box: React.RefObject<HTMLDivElement | null>) {
  const [lines, setLines] = useState<Line[]>([])
  useLayoutEffect(() => {
    const root = box.current
    if (!root) return
    const measure = () => {
      const r = root.getBoundingClientRect()
      const out: Line[] = []
      for (const i of today.intentions) {
        for (const ln of i.links) {
          const a = root.querySelector(`[data-node="${ln.target_id}"]`)?.getBoundingClientRect()
          const b = root.querySelector(`[data-node="${i.id}"]`)?.getBoundingClientRect()
          if (a && b) out.push({ x1: a.right - r.left, y1: a.top + a.height / 2 - r.top, x2: b.left - r.left, y2: b.top + b.height / 2 - r.top, key: `${i.id}-${ln.target_id}` })
        }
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
  const f = today.forecast
  const pending = today.analysis.pending
  const visibleSuggestions = today.suggestions.filter((g) => g.status !== 'dismissed')
  const accept = () =>
    act('plan.accepted', { plan_id: today.plan_id, candidate_ids: today.intentions.map((i) => i.id) }).then(set)

  return (
    <div className="space-y-6">
      <div className="flex items-baseline justify-between">
        <div>
          <div className="label">Morning intentions</div>
          <h1 className="text-2xl font-semibold">Your attention graph</h1>
        </div>
        <button className="btn-quiet" onClick={onAdd}>Add or correct an intention</button>
      </div>

      {today.analysis.fallback.length > 0 && (
        <p className="text-xs text-neutral-500">
          Parsed without Claude (no credentials), so links are keyword matches and there are no growth suggestions.
          Run <code>threadline llm set-key</code> for the real thing.
        </p>
      )}

      <div ref={box} className="relative grid grid-cols-[1fr_1.4fr_1fr] gap-6">
        <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible">
          {lines.map((l) => (
            <path key={l.key} d={`M${l.x1},${l.y1} C${(l.x1 + l.x2) / 2},${l.y1} ${(l.x1 + l.x2) / 2},${l.y2} ${l.x2},${l.y2}`}
              fill="none" stroke="#a3a3a3" strokeDasharray="4 3" className="reveal-2" />
          ))}
        </svg>

        <div className="space-y-2">
          <div className="label">Earlier, unfinished</div>
          {today.unfinished.length === 0 && <p className="text-xs text-neutral-400">Nothing carried over.</p>}
          {today.unfinished.map((o) => (
            <div key={o.id} data-node={o.id} className={`card text-sm ${o.decision === 'drop' ? 'opacity-40' : ''}`}>
              <div className="font-medium">{o.title}</div>
              {o.resume_note && <div className="text-xs text-neutral-500">resume: {o.resume_note}</div>}
              {!o.linked && (
                <div className="mt-2 flex gap-1.5">
                  <button className="btn-quiet text-xs" onClick={() => act('carryover.decided', { objective_id: o.id, decision: 'drop' }).then(set)}>
                    Let it go
                  </button>
                  <span className="text-xs text-neutral-400 self-center">kept for later otherwise</span>
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="space-y-2">
          <div className="label">Your intentions</div>
          {today.intentions.length === 0 && <p className="text-sm text-neutral-500">Reading what you said…</p>}
          {today.intentions.map((i, n) => (
            <Intention key={i.id} i={i} n={n} set={set} today={today} />
          ))}
        </div>

        <div className="space-y-2 reveal-3">
          <div className="label">Suggested</div>
          {pending.includes('plan_proposer') && <p className="text-xs text-neutral-400">Thinking about additions…</p>}
          {visibleSuggestions.length === 0 && !pending.includes('plan_proposer') && (
            <p className="text-xs text-neutral-400">No suggestions.</p>
          )}
          {visibleSuggestions.map((g) => (
            <div key={g.id} className={`card text-sm ${g.status === 'accepted' ? 'yours' : 'proposed'}`}>
              <div className="flex items-center gap-2"><span className="tag">{g.kind}</span>{g.minutes > 0 && <span className="tag">+{g.minutes}m</span>}</div>
              <div className="mt-1 font-medium">{g.text}</div>
              <div className="text-xs text-neutral-500">{g.why}</div>
              {g.status === 'proposed' && (
                <div className="mt-2 flex gap-1.5">
                  <button className="btn-quiet text-xs" onClick={() => act('suggestion.accepted', { suggestion_id: g.id }).then(set)}>Accept</button>
                  <button className="btn-quiet text-xs" onClick={() => act('suggestion.dismissed', { suggestion_id: g.id }).then(set)}>Dismiss</button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {f && (
        <div className="card proposed space-y-2 text-sm">
          <div className="label">Does the day fit?</div>
          <p>
            {f.over_min > 0
              ? `Over by ${f.over_min} min`
              : `Fits, with about ${-f.over_min} min to spare`}
            <span className="text-neutral-500"> · {f.need_min} min of your attention against {f.usable_min} usable ({f.available_min} available, less a buffer)</span>
          </p>
          {f.needs_choice && (
            <div className="space-y-1.5">
              <div className="font-medium">It doesn’t fit. Which one intention should be protected?</div>
              <div className="flex flex-wrap gap-1.5">
                {today.intentions.filter((i) => i.kind !== 'commitment').map((i) => (
                  <button key={i.id} className="btn-quiet" onClick={() => act('protection.chosen', { candidate_id: i.id }).then(set)}>{i.title}</button>
                ))}
              </div>
            </div>
          )}
          {f.concessions.length > 0 && (
            <ul className="list-disc pl-5 text-neutral-700">
              {f.concessions.map((c, k) => <li key={k}>{c.text} <span className="text-neutral-400">(rung {c.rung})</span></li>)}
            </ul>
          )}
        </div>
      )}

      {today.blocks.length > 0 && !f?.needs_choice && (
        <div className="space-y-3">
          <div className="label">Proposed day</div>
          <ol className="space-y-1.5">
            {today.blocks.map((b, k) => (
              <li key={b.block_id} className="card proposed flex items-baseline gap-3 py-2 text-sm">
                <span className="label w-12">{k === 0 ? 'Now' : k === 1 ? 'Next' : 'Later'}</span>
                <span className="font-medium">{b.kind === 'dispatch' || b.kind === 'batch' ? b.title : `${b.kind[0].toUpperCase()}${b.kind.slice(1)} · ${b.title}`}</span>
                {k < 2 && <span className="text-neutral-500">{b.minutes} min</span>}
                <span className="text-xs text-neutral-500">{b.lines.join(' · ')}</span>
              </li>
            ))}
          </ol>
          <button className="btn" onClick={accept} disabled={pending.includes('intent_parser')}>
            Accept the plan{f && f.concessions.length > 0 ? ' and its concessions' : ''}
          </button>
        </div>
      )}
    </div>
  )
}

function Intention({ i, n, today, set }: { i: Today['intentions'][number]; n: number } & Props) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(i.title)
  const [est, setEst] = useState(i.est_min)
  const nextKind = KINDS[(KINDS.indexOf(i.kind as (typeof KINDS)[number]) + 1) % KINDS.length]
  const save = () => {
    setEditing(false)
    act('candidate.edited', { candidate_id: i.id, title: title !== i.title ? title : null, est_min: est !== i.est_min ? est : null }).then(set)
  }
  return (
    <div data-node={i.id} style={{ animationDelay: `${n * 120}ms` }}
      className={`card reveal-1 text-sm ${i.origin === 'you' ? 'yours' : 'proposed'} ${i.deferred ? 'opacity-50' : ''}`}>
      {editing ? (
        <div className="flex gap-2">
          <input type="text" className="flex-1" value={title} onChange={(e) => setTitle(e.target.value)} />
          <input type="number" className="w-20" value={est} onChange={(e) => setEst(Number(e.target.value))} />
          <button className="btn-quiet" onClick={save}>Save</button>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-2">
          <button className="text-left font-medium" onClick={() => setEditing(true)} title="Edit">{i.title}</button>
          <button className="text-xs text-neutral-400" onClick={() => act('candidate.removed', { candidate_id: i.id }).then(set)} title="Remove">✕</button>
        </div>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-1.5">
        <button className="tag" title="Change kind" onClick={() => act('candidate.kind_changed', { candidate_id: i.id, kind: nextKind }).then(set)}>{i.kind}</button>
        <span className="tag">{i.est_min} min</span>
        {i.growth_min > 0 && <span className="tag">{i.efficient ? 'efficient mode' : `growth +${i.growth_min}m`}</span>}
        {i.deferred && <span className="tag">→ tomorrow</span>}
        {today.protection === i.id && <span className="tag">protected</span>}
      </div>
      {i.links.map((ln) => (
        <div key={ln.target_id} className="reveal-2 mt-1.5 flex items-center gap-2 text-xs text-neutral-500">
          <span>↖ continues “{ln.title}”: {ln.why}</span>
          <button className="underline" onClick={() => act('link.rejected', { candidate_id: i.id, target_id: ln.target_id }).then(set)}>
            not the same work
          </button>
        </div>
      ))}
    </div>
  )
}
