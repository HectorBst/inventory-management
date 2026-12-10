// Formats a date-only or ISO value ("2026-12-24") as "24 Dec 2026" (en) or "2026年12月24日" (ja).
// The API computes delivery dates on the UTC calendar, so we read them in UTC too:
// in local time a date-only string would show the previous day west of Greenwich.
// Returns null for an invalid value so callers decide what to show.
export function formatDeliveryDate(value, locale) {
  const date = new Date(value)
  if (isNaN(date.getTime())) return null
  return date.toLocaleDateString(locale === 'ja' ? 'ja-JP' : 'en-GB', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC'
  })
}

// Today plus a number of days, on the UTC calendar (same reference as the API).
export function addDaysUTC(days) {
  const date = new Date()
  date.setUTCDate(date.getUTCDate() + days)
  return date
}
