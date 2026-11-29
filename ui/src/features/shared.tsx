import { useState } from 'react'
import { act, type Answer, type Question, type Today } from '../api/client'

export type Props = { today: Today; set: (t: Today) => void }

/** One question from the bank. Choices send immediately; text sends on Save. */
export function QuestionField({ q, cadence, scope, answer, set }: {
  q: Question
  cadence: string
  scope: string
  answer?: Answer
  set: (t: Today) => void
}) {
  const [text, setText] = useState(answer?.text ?? '')
  const answered = answer && !answer.skipped
  const send = (fields: Record<string, unknown>) =>
    act('reflection.answered', { question_id: q.id, cadence, scope, ...fields }).then(set)
  const skip = () => act('reflection.skipped', { question_id: q.id, cadence, scope }).then(set)
  return (
    <div className="space-y-2">
      <div className="text-sm font-medium">{q.text}</div>
      {q.kind === 'choice' && (
        <div className="flex flex-wrap gap-1.5">
          {q.scale.map((label, i) => (
            <button key={i} onClick={() => send({ choice: i })}
              className={`rounded-md border px-2 py-1 text-xs ${answer?.choice === i ? 'border-neutral-900 bg-neutral-900 text-white' : 'border-neutral-300 bg-white hover:bg-neutral-100'}`}>
              {label}
            </button>
          ))}
        </div>
      )}
      {q.kind === 'multi' && (
        <div className="flex flex-wrap gap-1.5">
          {q.scale.map((label) => {
            const chosen = (answer?.text ?? '').split('|').includes(label)
            const toggle = () => {
              const now = new Set((answer?.text ?? '').split('|').filter(Boolean))
              if (chosen) now.delete(label); else now.add(label)
              send({ text: [...now].join('|') })
            }
            return (
              <button key={label} onClick={toggle}
                className={`rounded-md border px-2 py-1 text-xs ${chosen ? 'border-neutral-900 bg-neutral-900 text-white' : 'border-neutral-300 bg-white'}`}>
                {label}
              </button>
            )
          })}
        </div>
      )}
      {(q.kind === 'text' || q.kind === 'exercise') && (
        <div className="flex gap-2">
          <textarea className="w-full" rows={2} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Type or dictate" />
          <button className="btn-quiet self-start" disabled={!text.trim()} onClick={() => send({ text })}>
            {answered ? 'Saved' : 'Save'}
          </button>
        </div>
      )}
      {!answer && <button className="text-xs text-neutral-500 underline" onClick={skip}>Skip</button>}
      {answer?.skipped && <div className="text-xs text-neutral-400">Skipped</div>}
    </div>
  )
}

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <div className="label">{title}</div>
      {children}
    </section>
  )
}
