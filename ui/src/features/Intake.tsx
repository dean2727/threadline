import { useEffect, useRef, useState } from 'react'
import { act, newId } from '../api/client'
import { Feedback } from './Morning'
import { Graph } from './Graph'
import type { Props } from './shared'

type Draft = { submission_id: string; text: string }

// The draft lives in the browser under its submission ID, so a refresh before
// Submit keeps it, and a re-send after a refresh is recognised as the same one.
function useDraft(workday: string): [Draft, (text: string) => void, () => void] {
  const key = `threadline.draft.${workday}`
  const load = (): Draft => {
    try { return JSON.parse(localStorage.getItem(key) ?? '') } catch { return { submission_id: newId(), text: '' } }
  }
  const [draft, setDraft] = useState<Draft>(load)
  const update = (text: string) => {
    const next = { ...draft, text }
    setDraft(next)
    localStorage.setItem(key, JSON.stringify(next))
  }
  const reset = () => {
    const next = { submission_id: newId(), text: '' }
    setDraft(next)
    localStorage.setItem(key, JSON.stringify(next))
  }
  return [draft, update, reset]
}

type Recognition = { start(): void; stop(): void; continuous: boolean; interimResults: boolean; onresult: (e: any) => void; onend: () => void }

function Speak({ onText }: { onText: (t: string) => void }) {
  const [on, setOn] = useState(false)
  const rec = useRef<Recognition | null>(null)
  const Impl = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition
  if (!Impl) return null
  const toggle = () => {
    if (on) { rec.current?.stop(); return }
    const r: Recognition = new Impl()
    r.continuous = true
    r.interimResults = false
    r.onresult = (e: any) => {
      for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) onText(e.results[i][0].transcript)
    }
    r.onend = () => setOn(false)
    rec.current = r
    r.start()
    setOn(true)
  }
  return <button className="btn-quiet" onClick={toggle}>{on ? 'Stop' : 'Speak'}</button>
}

function Windows({ today, set }: Props) {
  const initial = today.windows.length ? today.windows : [{ start: '09:00', end: '12:30' }, { start: '13:30', end: '17:30' }]
  const [w, setW] = useState(initial)
  const save = () => act('intake.windows_set', { windows: w }).then(set)
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="label">Working</span>
      {w.map((x, i) => (
        <span key={i} className="flex items-center gap-1">
          <input type="time" value={x.start} onChange={(e) => setW(w.map((y, j) => (j === i ? { ...y, start: e.target.value } : y)))} />
          –
          <input type="time" value={x.end} onChange={(e) => setW(w.map((y, j) => (j === i ? { ...y, end: e.target.value } : y)))} />
        </span>
      ))}
      <button className="btn-quiet" onClick={() => setW([...w, { start: '18:00', end: '19:00' }])}>+</button>
      {w.length > 1 && <button className="btn-quiet" onClick={() => setW(w.slice(0, -1))}>−</button>}
      <button className="btn-quiet" onClick={save}>{today.windows.length ? 'Update' : 'Set'}</button>
      <span className="text-xs text-neutral-500">Threadline can’t see meetings, so leave them out.</span>
    </div>
  )
}

export function Intake({ today, set }: Props) {
  const [draft, update, reset] = useDraft(today.workday)
  const [editing, setEditing] = useState(today.submissions === 0)
  useEffect(() => { if (today.submissions === 0) setEditing(true) }, [today.submissions])
  const started = useRef(false)
  useEffect(() => {
    if (!started.current) { started.current = true; act('intake.started', {}, `intake-started-${today.workday}`).then(set) }
  }, [today.workday, set])

  const submit = async () => {
    if (!draft.text.trim()) return
    const t = await act('intake.submitted', { submission_id: draft.submission_id, transcript: draft.text.trim() }, draft.submission_id)
    reset()
    setEditing(false)
    set(t)
  }

  return (
    <div className="space-y-6">
      <Feedback today={today} />
      <Windows today={today} set={set} />
      {editing ? (
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold">What do you intend today?</h1>
          <p className="text-sm text-neutral-500">
            Say or type it, edit it, then submit. Mention who depends on what and by when; say what you want to understand better.
          </p>
          <textarea className="w-full" rows={5} value={draft.text} autoFocus onChange={(e) => update(e.target.value)}
            placeholder="Ship the split fix today, and really understand how leakage gets into evals. SDK sketch if there's time." />
          <div className="flex gap-2">
            <button className="btn" disabled={!draft.text.trim()} onClick={submit}>Submit intentions →</button>
            <Speak onText={(t) => update((draft.text ? draft.text + ' ' : '') + t)} />
            {today.submissions > 0 && <button className="btn-quiet" onClick={() => setEditing(false)}>Back to graph</button>}
          </div>
        </div>
      ) : (
        <Graph today={today} set={set} onAdd={() => setEditing(true)} />
      )}
    </div>
  )
}
