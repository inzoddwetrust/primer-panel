// vue-i18n over the built-in texts (./texts): the Composition API mode, the
// page in English alone (DM-323).

import { createI18n } from 'vue-i18n'
import { BUILT_IN, LANGUAGE, type Texts } from './texts'

export function createPanelI18n() {
  return createI18n<[Texts], string, false>({
    legacy: false,
    locale: LANGUAGE,
    fallbackLocale: LANGUAGE,
    messages: BUILT_IN as Record<string, Texts>,
  })
}
