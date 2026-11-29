import { act } from './api/client'
import { useToday } from './api/client'
import { Checkpoint, Day, Evening } from './features/Day'
import { Intake } from './features/Intake'
import { Feedback, Morning } from './features/Morning'

export default function App() {
  const { today, error, set } = useToday()
  if (error) return <Shell><p className="text-sm text-neutral-600">{error}</p></Shell>
  if (!today) return <Shell><p className="text-sm text-neutral-400">Loading…</p></Shell>

  const condition = today.condition === 'comparison' ? 'comparison day' : today.condition === 'development' ? 'development day' : null
  let body
  switch (today.phase) {
    case 'morning':
      body = <Morning today={today} set={set} />
      break
    case 'comparison':
      body = (
        <div className="space-y-4">
          <Feedback today={today} />
          <h1 className="text-2xl font-semibold">A day without Threadline</h1>
          <p className="text-sm text-neutral-600">
            Today was drawn as the week’s comparison day: no planning, no friction, no growth mode. Work as you
            would have before. The evening reflection still runs, because comparing days is the only way to tell
            whether Threadline helps.
          </p>
          <button className="btn-quiet" onClick={() => act('evening.started').then(set)}>End the day: reflect</button>
        </div>
      )
      break
    case 'intake':
      body = <Intake today={today} set={set} />
      break
    case 'checkpoint':
      body = <Checkpoint today={today} set={set} />
      break
    case 'evening':
      body = <Evening today={today} set={set} />
      break
    case 'closed':
      body = <p className="text-lg">Day closed. See you tomorrow morning.</p>
      break
    default:
      body = <Day today={today} set={set} />
  }

  return (
    <Shell>
      <header className="mb-8 flex items-baseline justify-between border-b border-neutral-200 pb-3">
        <div className="flex items-baseline gap-3">
          <span className="font-semibold">Threadline</span>
          <span className="text-sm text-neutral-500">{new Date(today.workday + 'T12:00').toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' })}</span>
          {condition && <span className="tag">{condition}</span>}
        </div>
        <span className="text-xs text-neutral-500">{today.status_line}</span>
      </header>
      {!today.llm_configured && today.phase !== 'closed' && (
        <p className="mb-6 text-xs text-neutral-500">
          No Claude credentials: intentions are parsed by simple rules and explain-backs wait to be graded.
          Run <code>threadline llm set-key</code>.
        </p>
      )}
      {body}
    </Shell>
  )
}

function Shell({ children }: { children: React.ReactNode }) {
  return <main className="mx-auto max-w-5xl px-6 py-8">{children}</main>
}
