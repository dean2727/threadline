import { useEffect, useRef, useState } from 'react'
import { act, newId } from '../api/client'
import { Feedback } from './Morning'
import { Graph } from './Graph'
import type { Props } from './shared'

type Draft = { submission_id: string; text: string }

// The draft lives in the browser under its submission ID, so a refresh before
// Submit keeps it, and a re-send after a refresh is recognised as the same one.
function useDraft(workday: string): [Draft, (value: string | ((old: string) => string)) => void, () => void] {
  const key = `threadline.draft.${workday}`
  const load = (): Draft => {
    try { return JSON.parse(localStorage.getItem(key) ?? '') } catch { return { submission_id: newId(), text: '' } }
  }
  const [draft, setDraft] = useState<Draft>(load)
  const current = useRef(draft)
  const update = (value: string | ((old: string) => string)) => {
    const text = typeof value === 'string' ? value : value(current.current.text)
    const next = { ...current.current, text }
    current.current = next
    setDraft(next)
    localStorage.setItem(key, JSON.stringify(next))
  }
  const reset = () => {
    const next = { submission_id: newId(), text: '' }
    current.current = next
    setDraft(next)
    localStorage.setItem(key, JSON.stringify(next))
  }
  return [draft, update, reset]
}

type Recognition = { start(): void; stop(): void; continuous: boolean; interimResults: boolean; onresult: (e: any) => void; onend: () => void; onerror: () => void }

function Speak({ onText, on, setOn }: { onText: (t: string) => void; on: boolean; setOn: (value: boolean) => void }) {
  const [error, setError] = useState('')
  const rec = useRef<Recognition | null>(null)
  useEffect(() => () => { if (rec.current) { rec.current.onresult = () => {}; rec.current.onend = () => {}; rec.current.stop() } }, [])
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
    setError('')
    r.onend = () => { rec.current = null; setOn(false) }
    r.onerror = () => setError('Microphone unavailable. Type here or use keyboard dictation.')
    rec.current = r
    try { r.start(); setOn(true) }
    catch { rec.current = null; setOn(false); setError('Couldn’t start the microphone. You can still type here.') }
  }
  return <><button className="btn-quiet" aria-pressed={on} onClick={toggle}>{on ? 'Stop dictation' : 'Speak'}</button>
    {error && <span role="status" className="error-note">{error}</span>}</>
}

function Windows({ today, set }: Props) {
  const initial = today.windows.length ? today.windows : [{ start: '09:00', end: '12:30' }, { start: '13:30', end: '17:30' }]
  const [w, setW] = useState(initial)
  const save = () => act('intake.windows_set', { windows: w }).then(set)
  return (
    <details className="aside-note"><summary>Working hours <span>{initial.map(x => x.start + '–' + x.end).join(' · ')}</span></summary>
    <div className="hours-editor">
      {w.map((x, i) => (
        <span key={i} className="flex items-center gap-1">
          <input type="time" aria-label={`Start of window ${i+1}`} value={x.start} onChange={(e) => setW(w.map((y, j) => (j === i ? { ...y, start: e.target.value } : y)))} />
          –
          <input type="time" aria-label={`End of window ${i+1}`} value={x.end} onChange={(e) => setW(w.map((y, j) => (j === i ? { ...y, end: e.target.value } : y)))} />
        </span>
      ))}
      <button className="btn-quiet" aria-label="Add a working window" onClick={() => setW([...w, { start: '18:00', end: '19:00' }])}>+</button>
      {w.length > 1 && <button className="btn-quiet" aria-label="Remove last working window" onClick={() => setW(w.slice(0, -1))}>−</button>}
      <button className="btn-quiet" onClick={save}>{today.windows.length ? 'Update' : 'Set'}</button>
      <span className="text-xs text-neutral-500">Threadline can’t see meetings, so leave them out.</span>
    </div></details>
  )
}

export function Intake({ today, set }: Props) {
  const [draft, update, reset] = useDraft(today.workday)
  const [adding, setEditing] = useState(false)
  const [recording, setRecording] = useState(false)
  const editing = today.submissions === 0 || adding
  const started = useRef(false)
  useEffect(() => {
    if (!started.current) { started.current = true; act('intake.started', {}, `intake-started-${today.workday}`).then(set) }
  }, [today.workday, set])

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    if (busy || !draft.text.trim()) return
    setBusy(true)
    setError('')
    try {
      const t = await act('intake.submitted', { submission_id: draft.submission_id, transcript: draft.text.trim() }, draft.submission_id)
      reset()
      setEditing(false)
      set(t)
    } catch { setError('Couldn’t submit your intentions. Your draft is saved here.') }
    finally { setBusy(false) }
  }

  return <section className={editing ? 'journal' : 'graph-sheet'}>
    {editing ? <>
      <div className="chapter"><span aria-hidden="true">☀</span>Morning intentions</div>
      <h1>{today.submissions ? 'What would you change?' : 'What would make today a good day?'}</h1>
      <p className="context-line">Speak or jot down what’s on your mind. You can edit it before your graph takes shape.</p>
      <textarea className="journal-input" aria-label="Your intentions" rows={4} value={draft.text} disabled={busy}
        onChange={e => update(e.target.value)} placeholder="Today I want to…" />
      <div className="actions">
        <button className="btn" disabled={busy || recording || !draft.text.trim()} onClick={submit}>{busy ? 'Submitting…' : 'Submit intentions →'}</button>
        <Speak on={recording} setOn={setRecording} onText={t => update(old => (old ? old + ' ' : '') + t)} />
        {today.submissions > 0 && <button className="text-action" disabled={recording || busy} onClick={() => setEditing(false)}>Back to graph</button>}
      </div>
      {error && <p role="alert" className="error-note">{error}</p>}
    </> : <Graph today={today} set={set} onAdd={() => setEditing(true)} />}
    <Windows today={today} set={set} />
    <Feedback today={today} />
  </section>
}
