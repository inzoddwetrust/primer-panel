// A secret whose value is a JSON object (DM-328, the letter of 20.12: a
// product keeps its connections' secrets as one JSON) -- shown as rows, a key
// a row; a row added, replaced or removed alone. The Panel builds the JSON
// from the value it read, every other key as it was; the order of the keys is
// kept, a new one goes last. The value of a row: a string as it is, anything
// else as its JSON.

export type Dict = Record<string, unknown>

// The object of a value, or null: a text that is no JSON, or JSON that is no
// object (a list, a number, a string).
export function dictOf(value: string | null | undefined): Dict | null {
  if (value === null || value === undefined) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(value)
  } catch {
    return null
  }
  return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed)
    ? (parsed as Dict)
    : null
}

// A row's value as the window shows it and takes it back.
export function rowText(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value)
}

// What a typed row becomes: a string stays a string; a row that held another
// JSON takes JSON when the text is one, else the text as a string.
export function rowValue(text: string, before: unknown): unknown {
  if (typeof before === 'string' || before === undefined) return text
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

// The value with one key set -- the others as they were, in their order.
export function withEntry(value: string, key: string, entry: unknown): string {
  const dict = dictOf(value) ?? {}
  return JSON.stringify({ ...dict, [key]: entry })
}

// The value without one key -- the others as they were.
export function withoutEntry(value: string, key: string): string {
  const dict = dictOf(value) ?? {}
  return JSON.stringify(Object.fromEntries(Object.entries(dict).filter(([k]) => k !== key)))
}
