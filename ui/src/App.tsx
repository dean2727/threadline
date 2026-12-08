import { act, useToday } from './api/client'
import { Day } from './features/Day'
import { Reflection } from './features/Reflection'
import { Intake } from './features/Intake'
import { Feedback, Morning } from './features/Morning'
import { Review } from './features/Review'
import { useEffect, useState } from 'react'

export default function App() {
  const { today, error, set } = useToday()
  const [reviewing, setReviewing] = useState(() => location.hash === '#review')
  useEffect(() => {
    const follow = () => {
      setReviewing(location.hash === '#review')
      if (location.hash === '#today' || location.hash === '#review') window.scrollTo({ top: 0, behavior: 'instant' })
    }
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [])
  if (!today) return <main className="journal"><p role="status">{error ?? 'Opening your day…'}</p></main>
  let body
  switch (today.phase) {
    case 'morning': body = <Morning today={today} set={set} />; break
    case 'comparison':
      body = <section className="journal"><div className="chapter"><span aria-hidden="true">☀</span>Comparison day</div>
        <h1>A day at your own pace.</h1><p className="context-line">Today you work without Threadline planning or prompts. Your evening reflection is here whenever you’re ready.</p>
        <button className="btn" onClick={() => act('evening.started').then(set)}>Evening reflection</button>
        <Feedback today={today} /></section>; break
    case 'intake': body = <Intake key={today.workday} today={today} set={set} />; break
    case 'checkpoint':
    case 'evening': body = <Reflection key={today.phase + today.workday + (today.checkpoint?.block_id ?? '')} today={today} set={set} />; break
    case 'closed': body = <section className="journal"><div className="chapter"><span aria-hidden="true">☾</span>Day closed</div>
      <h1>See you tomorrow.</h1><p className="context-line">Your unfinished work carries forward.</p></section>; break
    default: body = <Day today={today} set={set} />
  }
  if (reviewing) body = <Review close={() => { location.hash = 'today' }} />
  return (
    <div className="shell">
      <header className="masthead">
        <a className="wordmark" href="#today"><i className="thread-mark" aria-hidden="true" />Threadline</a>
        <nav className="masthead-nav" aria-label="Main">
          <a href="#today" aria-current={!reviewing ? 'page' : undefined}>Today</a>
          <a href="#review" aria-current={reviewing ? 'page' : undefined}>Review</a>
        </nav>
        <time dateTime={today.workday}>{new Date(today.workday + 'T12:00').toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}</time>
      </header>
      <main>{error && <p role="alert" className="error-note">{error}</p>}{body}</main>
      <footer className="session-footer"><details><summary>Session details{!today.llm_configured && ' · Basic mode'}</summary>
        <p>{today.status_line}</p>
        {today.condition && <p>{today.condition[0].toUpperCase() + today.condition.slice(1)} day</p>}
        {!today.llm_configured && <p>Basic mode uses keyword matches and reads none of your code. Sign in to Claude Code on this Mac (<code>claude</code>), or save an API key with <code>uv run threadline llm set-key</code>.</p>}
      </details></footer>
    </div>
  )
}
