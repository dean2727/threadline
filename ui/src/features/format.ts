/** "95" -> "1 h 35". Minutes are your attention, never elapsed or agent time. */
export const span = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${String(m % 60).padStart(2, '0')}` : ''}`)

/** What a reply demands of your thinking, in a word or two. */
export const DEMAND: Record<string, string> = {
  approve: 'go-ahead', review: 'review', position: 'your call', tradeoff: 'trade-off',
  understand_first: 'understand first', gap: 'check understanding', external: 'follow-up', none: 'nothing',
}
