// DM-235 (the dispatcher's word on the gate 25.12): a secret's value as a
// person types it. A key -- a value that begins with `-----BEGIN `, after
// spaces and empty lines -- keeps all its lines; any other value loses its
// line breaks, as a one-line field (`<input type="text">`) always took them
// out. The server keeps the same rule (`backend/app/passports/typed.py`).
// The field is one line that grows (a `<textarea rows="1">`, class
// `secret-value`); Enter in a value of one line sends the form, as it did.
export const KEY_START = '-----BEGIN '

export function isKey(value: string): boolean {
  return value.replace(/^[ \t\r\n]+/, '').startsWith(KEY_START)
}

export function asTyped(value: string): string {
  return isKey(value) ? value : value.replace(/[\r\n]/g, '')
}

// The field grown to its lines.
export function fit(area: HTMLTextAreaElement | null): void {
  if (!area) return
  area.style.height = 'auto'
  area.style.height = `${area.scrollHeight + area.offsetHeight - area.clientHeight}px`
}

// What was typed, kept by the rule -- the field holds it too.
export function typedIn(event: Event): string {
  const area = event.target as HTMLTextAreaElement
  const kept = asTyped(area.value)
  if (kept !== area.value) area.value = kept
  fit(area)
  return kept
}

// Enter: a line of a key; the form sent, in a value of one line.
export function enterIn(event: KeyboardEvent): void {
  const area = event.target as HTMLTextAreaElement
  if (isKey(area.value)) return
  event.preventDefault()
  area.form?.requestSubmit()
}
