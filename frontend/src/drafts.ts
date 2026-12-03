// What a person typed and has not saved yet, kept in the tab (DM-246, B3;
// the owner's word: a typed value is not lost to an error or a reload). The
// tab's own storage (``sessionStorage``): it goes with the tab, and each draft
// is wiped once saved. A browser that refuses the storage keeps nothing --
// the page works as before.

const PREFIX = 'primer-draft:'

export function draftOf(key: string): string {
  try {
    return window.sessionStorage.getItem(PREFIX + key) ?? ''
  } catch {
    return ''
  }
}

export function keepDraft(key: string, value: string): void {
  try {
    if (value === '') window.sessionStorage.removeItem(PREFIX + key)
    else window.sessionStorage.setItem(PREFIX + key, value)
  } catch {
    // no storage: nothing is kept, nothing breaks
  }
}

export function dropDraft(key: string): void {
  keepDraft(key, '')
}
