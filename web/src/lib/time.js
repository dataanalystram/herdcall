// Every time the server sends is an ISO string with an offset (stored UTC, rendered Europe/Dublin).
// The browser may be anywhere; the farm is in Ireland, so format on the farm's clock explicitly.
export const FARM_TZ = 'Europe/Dublin'

const fmt = (opts) => new Intl.DateTimeFormat('en-IE', { timeZone: FARM_TZ, ...opts })
const dayFmt = fmt({ weekday: 'short', day: 'numeric', month: 'short' })
const timeFmt = fmt({ hour: '2-digit', minute: '2-digit', hour12: false })
const ymdFmt = fmt({ year: 'numeric', month: '2-digit', day: '2-digit' })

export function toDate(v) {
  if (v instanceof Date) return v
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) return new Date(`${v}T12:00:00Z`) // a calendar date, not an instant
  return new Date(v)
}

export const day = (v) => (v ? dayFmt.format(toDate(v)) : '—')
export const clock = (v) => (v ? timeFmt.format(toDate(v)) : '—')
export const dayTime = (v) => (v ? `${day(v)} ${clock(v)}` : '—')

/** YYYY-MM-DD of an instant on the farm clock. */
export function farmYmd(v) {
  const parts = Object.fromEntries(ymdFmt.formatToParts(toDate(v)).map((p) => [p.type, p.value]))
  return `${parts.year}-${parts.month}-${parts.day}`
}

/** Whole days from the farm's today to a calendar date (negative = overdue). */
export function daysUntil(ymd, now = new Date()) {
  if (typeof ymd !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(ymd)) return null // e.g. a check-label row has no date
  const a = Date.UTC(...farmYmd(now).split('-').map((x, i) => (i === 1 ? +x - 1 : +x)))
  const b = Date.UTC(...ymd.slice(0, 10).split('-').map((x, i) => (i === 1 ? +x - 1 : +x)))
  return Math.round((b - a) / 86400000)
}

export function countdown(ymd, now = new Date()) {
  const d = daysUntil(ymd, now)
  if (d == null) return { text: 'check label', tone: 'rust' }
  if (d < 0) return { text: `${-d} day${d === -1 ? '' : 's'} overdue`, tone: 'rust' }
  if (d === 0) return { text: 'today', tone: 'hay' }
  if (d === 1) return { text: 'tomorrow', tone: 'hay' }
  return { text: `in ${d} days`, tone: d <= 3 ? 'hay' : 'ink' }
}
