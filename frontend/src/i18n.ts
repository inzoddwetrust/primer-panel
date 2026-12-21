// vue-i18n over the built-in texts (./texts): the Composition API mode, the
// page in the person's language -- English or Russian. A number and its word
// agree: a text with `{n}` names its forms through `|`, and the language's
// rule picks one by the number.

import { createI18n } from 'vue-i18n'
import { BUILT_IN, LANGUAGE, keepLanguage, startLanguage, type Texts } from './texts'

// Russian: "1 минуту | 2 минуты | 5 минут" -- one, few, many.
function russian(n: number, forms: number): number {
  const last = Math.abs(n) % 100
  const digit = last % 10
  const form = last > 10 && last < 20 ? 2 : digit === 1 ? 0 : digit >= 2 && digit <= 4 ? 1 : 2
  return Math.min(form, forms - 1)
}

export function createPanelI18n(locale: string = startLanguage()) {
  return createI18n<[Texts], string, false>({
    legacy: false,
    locale,
    fallbackLocale: LANGUAGE,
    messages: BUILT_IN as Record<string, Texts>,
    pluralRules: { ru: russian },
  })
}

// The person chose a language: the page speaks it at once, and next time too.
export function chooseLanguage(locale: { value: string }, code: string): void {
  locale.value = code
  keepLanguage(code)
  document.documentElement.lang = code
}
