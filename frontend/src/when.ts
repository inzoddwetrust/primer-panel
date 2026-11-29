// Moments and lengths as the canvas says them (DM-221): "сегодня 02:19",
// "вчера 04:15", "26 ноября", "30 секунд назад", "58 с", "2 мин". The words
// are the texts' (`w.time.*`); the numbers and the months are the browser's
// Intl in the page's language. A moment that does not read is shown as it is.

export type Translate = (key: string, values?: Record<string, unknown>) => string

function parsed(moment: string | null | undefined): Date | null {
  if (!moment) return null
  const at = new Date(moment)
  return Number.isNaN(at.getTime()) ? null : at
}

function sameDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  )
}

// "сегодня 02:19" / "вчера 04:15" / "26 ноября" -- a day further than
// yesterday shows no time, as the canvas' history.
export function dayAndTime(
  moment: string | null | undefined,
  t: Translate,
  locale: string,
  now: Date = new Date(),
  at = false,
): string {
  const when = parsed(moment)
  if (when === null) return moment ?? ''
  const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(when)
  if (sameDay(when, now)) return t(at ? 'w.time.today_at' : 'w.time.today', { time })
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (sameDay(when, yesterday)) return t(at ? 'w.time.yesterday_at' : 'w.time.yesterday', { time })
  return date(moment, locale)
}

// "17 февраля" -- a date with no time.
export function date(moment: string | null | undefined, locale: string): string {
  const at = parsed(moment)
  if (at === null) return moment ?? ''
  return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long' }).format(at)
}

// "30 секунд назад" -- how long ago; with `short`, the fleet's "30 с назад".
export function ago(
  moment: string | null | undefined,
  t: Translate,
  now: Date = new Date(),
  short = false,
): string {
  const at = parsed(moment)
  if (at === null) return moment ?? ''
  const seconds = Math.max(0, Math.round((now.getTime() - at.getTime()) / 1000))
  if (seconds < 60) return t(short ? 'w.time.s_ago' : 'w.time.seconds_ago', { n: seconds })
  if (seconds < 3600) return t('w.time.minutes_ago', { n: Math.round(seconds / 60) })
  if (seconds < 86400) return t('w.time.hours_ago', { n: Math.round(seconds / 3600) })
  return t('w.time.days_ago', { n: Math.round(seconds / 86400) })
}

// "58 с" / "2 мин" / "1 ч" -- a length.
export function length(seconds: number | null, t: Translate): string {
  if (seconds === null || !Number.isFinite(seconds)) return ''
  const whole = Math.max(0, Math.round(seconds))
  if (whole < 60) return t('w.time.s', { n: whole })
  if (whole < 3600) return t('w.time.min', { n: Math.round(whole / 60) })
  return t('w.time.h', { n: Math.round(whole / 3600) })
}

export function between(start: string | null, end: string | null): number | null {
  const a = parsed(start)
  const b = parsed(end)
  return a === null || b === null ? null : (b.getTime() - a.getTime()) / 1000
}

// "58 секунд" / "2 минуты" -- a length in words (the run's summary); with
// `short`, the history's "58 с". The form of the word by the number: one /
// few / many (the Russian rule; English has one and many).
export function lengthLong(seconds: number | null, t: Translate, short = false): string {
  if (short) return length(seconds, t)
  if (seconds === null || !Number.isFinite(seconds)) return ''
  const whole = Math.max(0, Math.round(seconds))
  const [unit, n] =
    whole < 60
      ? ['s', whole]
      : whole < 3600
        ? ['min', Math.round(whole / 60)]
        : ['h', Math.round(whole / 3600)]
  return t(`w.time.long_${unit}_${form(n)}`, { n })
}

export function form(n: number): 'one' | 'few' | 'many' {
  const tens = n % 100
  const ones = n % 10
  if (ones === 1 && tens !== 11) return 'one'
  if (ones >= 2 && ones <= 4 && (tens < 12 || tens > 14)) return 'few'
  return 'many'
}
