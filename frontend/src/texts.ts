// The texts of the page: built into the image, in two languages -- English
// and Russian (the owner's word 21.12). They are the messages of vue-i18n
// (./i18n); the texts of a refused sign-in are keyed by the API's codes
// (./login). A name the server's data gives -- a stack, a key, a command --
// is no text of the Panel's and is shown as it is in every language.

import en from './texts/en.json'
import ru from './texts/ru.json'

export type Texts = typeof en

// the language of a browser that has chosen none and asks for no other
export const LANGUAGE = 'en'

export const BUILT_IN: Readonly<Record<'en' | 'ru', Texts>> = { en, ru }

export const LANGUAGES = Object.keys(BUILT_IN) as readonly (keyof typeof BUILT_IN)[]

// The person's choice is kept in the browser: it is theirs on this device,
// before the sign-in too.
const KEPT = 'panel.language'

function known(code: string | null | undefined): code is keyof typeof BUILT_IN {
  return typeof code === 'string' && (LANGUAGES as readonly string[]).includes(code)
}

// The language the page starts in: the one chosen here before; else the
// browser's, when the Panel speaks it; else English.
export function startLanguage(): keyof typeof BUILT_IN {
  try {
    const kept = localStorage.getItem(KEPT)
    if (known(kept)) return kept
  } catch {
    // a browser that keeps nothing: its own language decides
  }
  const own = typeof navigator === 'undefined' ? '' : (navigator.language ?? '')
  const short = own.toLowerCase().split('-')[0]
  return known(short) ? short : LANGUAGE
}

export function keepLanguage(code: string): void {
  if (!known(code)) return
  try {
    localStorage.setItem(KEPT, code)
  } catch {
    // not kept: the choice lives until the page is closed
  }
}
