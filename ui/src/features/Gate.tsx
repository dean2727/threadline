import { useEffect, useState } from 'react'
import { act, type Today } from '../api/client'

const SEEN = 'threadline.pushed'
const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** What the gate raised in this block. An interruption also raises a
 *  notification on this device, once, if you allowed it. */
export function Gate({ today, set }: { today: Today; set: (t: Today) => void }) {
  useEffect(() => {
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return
    const seen = new Set<string>(JSON.parse(localStorage.getItem(SEEN) ?? '[]'))
    for (const g of today.gates) {
      if (g.step !== 'interrupt' || seen.has(g.id)) continue
      new Notification(`Threadline: ${g.title}`, { body: g.reason, tag: g.id })
      seen.add(g.id)
    }
    localStorage.setItem(SEEN, JSON.stringify([...seen].slice(-50)))
  }, [today.gates])
  if (!today.gates.length) return null
  return (
    <div className="space-y-2">
      {today.gates.map(g => (
        <div key={g.id} className={`card gate ${g.step}`}>
          <p className="label">{g.step === 'interrupt' ? 'Needs you now' : 'Wrap up at your next breakpoint'}</p>
          <p><strong>{g.title}</strong></p>
          <p className="muted small">{g.reason} Start by {clock(g.start_by)}.</p>
          <div className="actions">
            <button className="btn-quiet" onClick={() => act('gate.acknowledged', { gate_id: g.id }).then(set)}>Got it</button>
          </div>
        </div>
      ))}
    </div>
  )
}

/** Allow this device to show interruptions. Only the gate's "needs you now" ever uses it. */
export function AllowPush() {
  const [state, setState] = useState(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)
  if (state !== 'default') return null
  return (
    <p className="muted small">Interruptions are rare: only a commitment that can’t wait.{' '}
      <button className="text-action" onClick={() => void Notification.requestPermission().then(setState)}>Let this device show them</button></p>
  )
}
