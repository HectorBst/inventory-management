// Formats a date-only or ISO value ("2026-12-24") as "24 Dec 2026" (en) or "2026年12月24日" (ja).
// By default the date is read on the UTC calendar, because the API computes delivery dates in UTC:
// in local time a date-only string would show the previous day west of Greenwich.
// The optional third argument picks another calendar: an IANA zone name ("Asia/Tokyo"), or
// "local" for the zone of the user's device. Use "local" for an instant such as a submission
// time, so that a user in Tokyo does not see the day before until 9:00.
// Returns null for a missing or invalid value so callers decide what to show.
export function formatDeliveryDate(value, locale, timeZone = 'UTC') {
  // new Date(null) is 1 Jan 1970 and new Date('') is invalid: only the first needs this guard
  if (value === null || value === undefined || value === '') return null
  const date = new Date(value)
  if (isNaN(date.getTime())) return null
  return date.toLocaleDateString(locale === 'ja' ? 'ja-JP' : 'en-GB', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: timeZone === 'local' ? undefined : timeZone
  })
}

// Today plus a number of days, on the UTC calendar (same reference as the API).
export function addDaysUTC(days) {
  const date = new Date()
  date.setUTCDate(date.getUTCDate() + days)
  return date
}
