import process from 'node:process'
import { afterEach, describe, expect, it } from 'vitest'
import { formatDate, formatReleaseDate } from '../format.js'

const zone = process.env.TZ
afterEach(() => {
  if (zone === undefined) delete process.env.TZ
  else process.env.TZ = zone
})

// The furthest behind and ahead of UTC, and UTC itself, with their offsets in minutes.
const ZONES = [['Etc/GMT+12', 720], ['UTC', 0], ['Pacific/Kiritimati', -840]]

const long = (year, month, day) => new Date(year, month - 1, day).toLocaleDateString(undefined, { dateStyle: 'medium' })

describe.each(ZONES)('release dates in %s', (name, offset) => {
  // `now` is made after the zone is set, from local calendar parts.
  const at = (year, month, day, hour = 12) => {
    process.env.TZ = name
    const now = new Date(year, month - 1, day, hour)
    expect(now.getTimezoneOffset()).toBe(offset)
    return now
  }

  it('shows only the year for a December 31 still to come', () => {
    expect(formatReleaseDate('2027-12-31', at(2026, 6, 1))).toBe('2027, date not announced')
    expect(formatReleaseDate('2026-12-31', at(2026, 12, 30, 23))).toBe('2026, date not announced')
  })

  it('keeps the exact date once it has arrived', () => {
    expect(formatReleaseDate('2026-12-31', at(2026, 12, 31, 0))).toBe(long(2026, 12, 31))
    expect(formatReleaseDate('2025-12-31', at(2026, 1, 1, 0))).toBe(long(2025, 12, 31))
  })

  it('never shifts another date by a day', () => {
    const now = at(2026, 6, 1)
    expect(formatReleaseDate('2027-12-30', now)).toBe(long(2027, 12, 30))
    expect(formatReleaseDate('2027-01-01', now)).toBe(long(2027, 1, 1))
    expect(formatDate('2019-05-28')).toBe(long(2019, 5, 28))
    expect(formatDate('2019-05-28')).toContain('28')
  })
})
