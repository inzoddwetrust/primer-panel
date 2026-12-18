// The texts of the page: built into the image, English alone (DM-323; the
// owner's word 08.12, 16.12: no Russian). They are the messages of vue-i18n
// (./i18n); the texts of a refused sign-in are keyed by the API's codes
// (./login).

import en from './texts/en.json'

export type Texts = typeof en

export const LANGUAGE = 'en'

export const BUILT_IN: Readonly<Record<typeof LANGUAGE, Texts>> = { en }
