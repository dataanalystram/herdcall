import { describe, it, expect } from 'vitest'
import { clock, day, farmYmd, daysUntil, countdown } from './time.js'

describe('farm clock (Europe/Dublin)', () => {
  it('renders summer instants in IST and winter in GMT regardless of browser zone', () => {
    expect(clock('2026-07-14T06:30:00+00:00')).toBe('07:30')
    expect(clock('2026-12-30T07:00:00+00:00')).toBe('07:00')
  })
  it('a late-evening UTC instant is already tomorrow on the farm in summer', () => {
    expect(farmYmd('2026-07-14T23:30:00Z')).toBe('2026-07-15')
  })
  it('calendar dates are not shifted by timezones', () => {
    expect(day('2027-01-19')).toMatch(/19 Jan/)
  })
  it('countdowns', () => {
    const now = new Date('2026-12-30T10:00:00Z')
    expect(daysUntil('2026-12-31', now)).toBe(1)
    expect(countdown('2026-12-29', now)).toEqual({ text: '1 day overdue', tone: 'rust' })
    expect(countdown('2026-12-30', now).text).toBe('today')
    expect(countdown('2027-01-09', now)).toEqual({ text: 'in 10 days', tone: 'ink' })
  })
  it('null or missing dates never throw (check-label rows have no meat date)', () => {
    expect(daysUntil(null)).toBeNull()
    expect(daysUntil(undefined)).toBeNull()
    expect(daysUntil('')).toBeNull()
    expect(countdown(null)).toEqual({ text: 'check label', tone: 'rust' })
    expect(day(null)).toBe('—')
  })
})
