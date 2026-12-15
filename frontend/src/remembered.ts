// What a person typed last in a field the machine needs and the Panel has no
// number of its own for (DM-312, the owner's word 14.12: no number in the
// code) -- how many lines of a log, since when: kept by this browser for this
// person, offered the next time. Storage may be off or full: then nothing is
// kept and nothing breaks.

export const LOG_LINES = 'panel.logs.lines'
export const LOG_SINCE = 'panel.logs.since'

export function remembered(key: string): string {
  try {
    return globalThis.localStorage?.getItem(key) ?? ''
  } catch {
    return ''
  }
}

export function remember(key: string, value: string): void {
  if (value === '') return
  try {
    globalThis.localStorage?.setItem(key, value)
  } catch {
    // a browser that keeps nothing: the field is empty next time
  }
}

// The machine's own forms (DM-309): a count of lines, docker's `--since`.
export const LINES = '^[1-9][0-9]{0,5}$'
export const SINCE = '^[0-9A-Za-z:.+-]+$'
