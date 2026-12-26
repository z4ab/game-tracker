// A plain date (YYYY-MM-DD) is a calendar day: parsing it as UTC would show the day before
// west of Greenwich. Timestamps end in Z and are converted to local time.
export function formatDate(value) {
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  const date = day ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3])) : new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, { dateStyle: 'medium' })
}

// IGDB stores "some time in that year" as December 31, so a future one is only a year.
// Plain dates compare correctly as text; today is the reader's own calendar day.
export function formatReleaseDate(value, now = new Date()) {
  const today = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
  return value.endsWith('-12-31') && value > today ? `${value.slice(0, 4)}, date not announced` : formatDate(value)
}

// Display only: IGDB's name for the PC platform is too long for a narrow column.
export const platformName = (name) => (name === 'PC (Microsoft Windows)' ? 'PC' : name)

export const capitalize = (s) => s[0].toUpperCase() + s.slice(1)

export const STATUSES = ['backlog', 'playing', 'completed']
export const STATUS_OPTIONS = STATUSES.map((s) => ({ value: s, label: capitalize(s) }))

// Only a path on this site may be returned to after login.
export function safeNext(next) {
  if (!next || !next.startsWith('/')) return '/'
  const url = new URL(next, window.location.origin)
  if (url.origin !== window.location.origin || /^\/(login|register)\/?$/.test(url.pathname)) return '/'
  // "/.//host" normalises to "//host", which a link would read as another site.
  if (url.pathname.startsWith('//')) return '/'
  return url.pathname + url.search + url.hash
}

export const loginPath = (location, page = 'login') =>
  `/${page}?next=${encodeURIComponent(location.pathname + location.search)}`
