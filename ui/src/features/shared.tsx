import { useEffect, useRef } from 'react'
import type { Today } from '../api/client'

export type Props = { today: Today; set: (t: Today) => void }

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2>{title}</h2>
      {children}
    </section>
  )
}

/** A modal: Escape, the close button or a tap outside it closes it. */
export function Popup({ open, close, label, children }: { open: boolean; close: () => void; label: string; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  return (
    <dialog ref={ref} className="popup" aria-label={label} onClose={close} onClick={e => { if (e.target === ref.current) close() }}>
      {open && <div className="popup-body">
        <button className="popup-close" aria-label="Close" onClick={close}>✕</button>
        {children}
      </div>}
    </dialog>
  )
}
