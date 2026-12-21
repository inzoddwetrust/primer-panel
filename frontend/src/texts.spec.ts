import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { BUILT_IN, LANGUAGE } from './texts'
import { LOGIN_REFUSALS } from './login'

// Every key of a nested object of texts, as a dotted path.
function keys(texts: object, prefix = ''): string[] {
  return Object.entries(texts).flatMap(([key, value]) =>
    typeof value === 'object' && value !== null
      ? keys(value as object, `${prefix}${key}.`)
      : [`${prefix}${key}`],
  )
}

// The codes of a refused sign-in, as the API names them (LoginRefusal of
// app/access/login.py, DM-150), written out here.
const API_REFUSALS = [
  'restart',
  'try_later',
  'refused',
  'defect',
  'unavailable',
  'foreign_state',
  'stranger',
  'deactivated',
  'invite_invalid',
]

// Changed by DM-151: the texts are nested messages of vue-i18n, every code
// of a refused sign-in has its text. Changed by DM-323: English alone.
// Changed by the owner's word 21.12: English and Russian.
describe('the built-in texts', () => {
  it('are English and Russian, English where none is chosen', () => {
    expect(Object.keys(BUILT_IN)).toEqual(['en', 'ru'])
    expect(LANGUAGE).toBe('en')
    expect(keys(BUILT_IN.en).length).toBeGreaterThan(100)
  })

  it('have a text for every code of a refused sign-in, and the page knows them all', () => {
    expect([...LOGIN_REFUSALS]).toEqual(API_REFUSALS)
    const refusal = BUILT_IN.en.refusal
    expect(Object.keys(refusal).sort()).toEqual([...API_REFUSALS, 'unknown', 'your_id'].sort())
    for (const value of Object.values(refusal)) {
      expect(value).not.toBe('')
    }
  })
})

describe('the languages of the product', () => {
  // primer.yaml declares what the built-in texts are: the machine checks an
  // instance's languages against the file
  it('are its built-in texts, as primer.yaml declares them', () => {
    // vitest runs in frontend/, the package's root (vitest.config.ts)
    const file = join(process.cwd(), '..', 'primer.yaml')
    const line = readFileSync(file, 'utf-8')
      .split('\n')
      .find((text) => text.startsWith('languages:'))
    const declared = (line ?? '').replace(/#.*$/, '').match(/\[(.*)\]/)?.[1] ?? ''
    expect(declared.split(',').map((code) => code.trim())).toEqual(Object.keys(BUILT_IN))
  })
})
