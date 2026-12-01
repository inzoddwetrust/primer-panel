import { describe, expect, it } from 'vitest'
import { codeText, CODES, paramsOf } from './codes'

// The words of the machine's codes (DM-238): its catalog in every language,
// the parameters presented as the machine presents them.

describe('the words of a code', () => {
  it('fill the template with the values, in the language asked', () => {
    expect(codeText('en', 'build:no-image', { service: 'app', commit: 'abc' })).toBe(
      'no image of app at abc after the build',
    )
    expect(codeText('ru', 'build:no-image', { service: 'app', commit: 'abc' })).toBe(
      'после сборки нет образа app на abc',
    )
  })

  it('present a list as a shell reads it, an empty one, a null and a moment', () => {
    expect(
      codeText('en', 'command-failed', { argv: ['docker', 'run', "it's here"], exit_code: 2 }),
    ).toBe(`command failed: docker run 'it'"'"'s here' — exit code 2`)
    expect(codeText('en', 'command-failed', { argv: [], exit_code: 1 })).toBe(
      `command failed: ${CODES['en']?.['@empty']} — exit code 1`,
    )
    expect(codeText('en', 'run/no-verdict', { ended_at: null })).toBe(
      `no verdict; the journal ends at ${CODES['en']?.['@null:ended_at']}`,
    )
    expect(codeText('en', 'after-failure', { phase: 'build', stack: 'shop', name: 'build' })).toBe(
      'after the failure of build shop · build',
    )
  })

  it('fill a parameter with !r as the repr of Python, and a double brace as one (DM-241)', () => {
    expect(codeText('en', 'refused/unknown-verb', { verb: 'dance', verbs: 'a b' })).toBe(
      "unknown verb 'dance'; verbs: a b",
    )
    expect(codeText('en', 'passport/R18.repo-name', { path: 'product.repo' })).toBe(
      'product.repo: passport rule 18: the name of a repository is ^[a-z0-9][a-z0-9_-]{0,62}$: it names /opt/<stack>',
    )
  })

  it('are none for a code no catalog knows; a language with no file is English', () => {
    expect(codeText('en', 'no_such:code', {})).toBeNull()
    expect(codeText('de', 'build:no-image', { service: 'a', commit: 'b' })).toBe(
      'no image of a at b after the build',
    )
  })

  it('every language has every code of English', () => {
    const english = Object.keys(CODES['en'] ?? {}).sort()
    expect(english.length).toBeGreaterThan(600)
    for (const [language, catalog] of Object.entries(CODES)) {
      expect(Object.keys(catalog).sort(), language).toEqual(english)
    }
  })

  it('take the parameters of a reason or a finding, not what names it', () => {
    expect(paramsOf({ code: 'a:b', stack: 's', name: 'n', what: 'w', path: '/x' })).toEqual({
      path: '/x',
    })
  })
})
