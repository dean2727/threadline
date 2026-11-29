import type { Today } from '../api/client'

export type Props = { today: Today; set: (t: Today) => void }

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <div className="label">{title}</div>
      {children}
    </section>
  )
}
