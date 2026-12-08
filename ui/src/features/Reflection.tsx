import { useEffect, useRef, useState } from 'react'
import { act, type Question, type Today } from '../api/client'
import type { Props } from './shared'

type Outcome = 'finished' | 'unfinished'

function questionsFor(today: Today, evening: boolean, outcome: Outcome) {
  const ids = evening ? today.evening_question_ids : today.checkpoint!.question_ids
  const low = (id: string) => (today.evening_answers[id]?.choice ?? 4) <= 1
  return ids.map(id => today.questions[id]).filter((q): q is Question => {
    if (!q) return false
    if (q.only_if === 'unfinished') return outcome === 'unfinished'
    if (q.only_if === 'fatigue_or_confidence_low') return low('daily.fatigue.v1') || low('daily.confidence.v1')
    return true
  })
}

export function Reflection({ today, set }: Props) {
  const cp = today.checkpoint
  const evening = today.phase === 'evening'
  const scope = evening ? today.workday : cp!.block_id
  const answers = evening ? today.evening_answers : cp!.answers
  const [outcome, setOutcome] = useState<Outcome>('finished')
  const [note, setNote] = useState('')
  const items = cp?.items ?? []  // more than one when the block covers a shared context
  const [doneIds, setDoneIds] = useState<string[]>([])
  const questions = questionsFor(today, evening, outcome)
  const [step, setStep] = useState(() => evening ? questions.find(q => !answers[q.id])?.id ?? 'finish' : 'outcome')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const [error, setError] = useState('')
  const finishFrom = useRef<string | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const index = questions.findIndex(q => q.id === step)
  const q = questions[index]
  const finishing = step !== 'outcome' && !q
  const answer = answers[step]
  const draft = drafts[step] ?? answer?.text ?? ''
  const chosen = draft.split('|').filter(Boolean)
  const isNote = q?.only_if === 'unfinished'
  const waitingForExercise = q?.kind === 'exercise' && !cp?.exercise
  const closeLabel = evening ? 'Close the day' : 'Close the block'

  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }, [step])

  function move(id: string) {
    if (id === 'finish') finishFrom.current = step
    setError('')
    setStep(id)
  }
  function advance(view: Today) {
    const list = questionsFor(view, evening, outcome)
    move(list[list.findIndex(item => item.id === step) + 1]?.id ?? 'finish')
  }
  async function save(type: string, fields: Record<string, unknown>, advanceAfter = true) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setError('')
    try {
      const view = await act(type, fields)
      set(view)
      if (advanceAfter) advance(view)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Couldn’t save that. Try again.')
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  const record = (fields: Record<string, unknown>) =>
    save('reflection.answered', { question_id: step, cadence: evening ? 'daily' : 'block', scope, ...fields })
  function skip() {
    if (isNote) { setNote(''); advance(today); return }
    void save('reflection.skipped', { question_id: step, cadence: evening ? 'daily' : 'block', scope })
  }
  function back() {
    if (finishing && finishFrom.current && (finishFrom.current === 'outcome' || questions.some(item => item.id === finishFrom.current))) {
      move(finishFrom.current)
      return
    }
    const prev = finishing ? questions.at(-1) : questions[index - 1]
    move(prev?.id ?? 'outcome')
  }
  function close() {
    void save(evening ? 'day.closed' : 'checkpoint.completed', evening ? {} : {
      block_id: scope, outcome, resume_note: outcome === 'unfinished' && note.trim() ? note.trim() : null,
      ...(items.length > 1 ? { completed_ids: doneIds } : {}),
    }, false)
  }

  const title = finishing ? (evening ? 'Ready to call it a day?' : 'Ready to close this block?')
    : step === 'outcome' ? 'How did this block go?'
    : (q.kind === 'exercise' && cp?.exercise) || q.text
  return (
    <section className="journal" aria-labelledby="reflection-title">
      <div className="journal-top">
        <div className="chapter"><span aria-hidden="true">{evening ? '☾' : '◷'}</span>{evening ? 'Evening reflection' : 'Block check-in'}</div>
        {q && <span className="folio">{index + 1} of {questions.length}</span>}
      </div>
      {q && <div className="page-marks" aria-hidden="true">{questions.map((item, i) =>
        <span key={item.id} className={i === index ? 'current' : answers[item.id] ? 'visited' : ''} />)}</div>}
      <h1 ref={heading} id="reflection-title" tabIndex={-1}>{title}</h1>
      {!evening && step === 'outcome' && <p className="context-line">{cp?.title}</p>}
      {finishing ? <>
        <p className="context-line">{evening ? 'Your saved reflections will be here tomorrow.' :
          outcome === 'unfinished' ? 'Unfinished work carries forward.' : 'This block will be marked finished.'}</p>
        {!evening && outcome === 'unfinished' && <label className="field-label">Leave yourself a place to pick up (optional)
          <textarea className="journal-input" rows={2} value={note} onChange={e => setNote(e.target.value)} /></label>}
        <button className="btn" disabled={busy} onClick={close}>{closeLabel}</button>
      </> : step === 'outcome' && items.length > 1 ? (
        <>
          <p className="context-line">Tick what you finished. The rest carries forward.</p>
          <div className="answer-list">{items.map(item =>
            <label key={item.id} className="answer-option check-option">
              <input type="checkbox" checked={doneIds.includes(item.id)}
                onChange={e => setDoneIds(e.target.checked ? [...doneIds, item.id] : doneIds.filter(id => id !== item.id))} />
              {item.title}</label>)}</div>
          <button className="btn" onClick={() => {
            const value: Outcome = doneIds.length === items.length ? 'finished' : 'unfinished'
            setOutcome(value)
            move(questionsFor(today, evening, value)[0]?.id ?? 'finish')
          }}>Continue <span aria-hidden="true">→</span></button>
        </>
      ) : step === 'outcome' ? (
        <div className="answer-list">{(['finished','unfinished'] as const).map(value =>
          <button key={value} className="answer-option" onClick={() => {
            setOutcome(value)
            move(questionsFor(today, evening, value)[0]?.id ?? 'finish')
          }}>{value === 'finished' ? 'I finished it' : 'I’ll come back to it'}<span aria-hidden="true">→</span></button>)}</div>
      ) : q.kind === 'choice' ? (
        <div className="answer-list">{q.scale.map((label, i) =>
          <button key={label} className="answer-option" disabled={busy} aria-pressed={answer?.choice === i && !answer.skipped}
            onClick={() => record({ choice: i })}>{label}<span aria-hidden="true">{answer?.choice === i ? '✓' : '→'}</span></button>)}</div>
      ) : waitingForExercise ? <p role="status" className="context-line">
        {cp?.exercise_pending ? 'Preparing a question from this block…' : 'There’s no exercise for this block.'}</p> : (
        <>
          {q.kind === 'multi' ? <>
            <p className="context-line">Pick any that fit.</p>
            <div className="multi-options">{q.scale.map(label =>
              <button key={label} disabled={busy} className="answer-chip" aria-pressed={chosen.includes(label)}
                onClick={() => setDrafts({ ...drafts, [step]: (chosen.includes(label) ? chosen.filter(c => c !== label) : [...chosen, label]).join('|') })}>
                {label}</button>)}</div>
          </> : <textarea className="journal-input" aria-labelledby="reflection-title" rows={3} placeholder={isNote ? 'A note to pick up from…' : 'In your own words…'}
            disabled={busy} value={isNote ? note : draft} onChange={e => isNote ? setNote(e.target.value) : setDrafts({ ...drafts, [step]: e.target.value })} />}
          <button className="btn" disabled={busy || !(isNote ? note : draft).trim()}
            onClick={() => isNote ? advance(today) : record({ text: draft.trim() })}>Continue <span aria-hidden="true">→</span></button>
        </>
      )}
      {error && <p role="alert" className="error-note">{error}</p>}
      <nav className="reflection-nav" aria-label="Reflection navigation">
        {(index > 0 || (!evening && step !== 'outcome') || (finishing && questions.length > 0)) &&
          <button className="text-action" disabled={busy} onClick={back}>← Back</button>}
        {q && <button className="text-action" disabled={busy} onClick={skip}>Skip this question</button>}
        {!finishing && step !== 'outcome' && <button className="text-action finish-early" disabled={busy}
          onClick={() => move('finish')}>Finish here</button>}
      </nav>
    </section>
  )
}
