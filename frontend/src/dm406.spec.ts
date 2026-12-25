import { describe, expect, it } from 'vitest'
import { codeText } from './codes'
import { outcomeOf, type Say } from './outcome'
import type { Findings } from './run'
import { stepWord } from './words'

// DM-406 (the machine v0.1.36, its DM-405): `restore_scope` goes in
// `install --restore` too, in the stack `pridem-restore`; a backup that holds
// a database's volume and not its dump is red there -- the page says where it
// stopped and why in words, in either language, never the code.

function say(locale: string): Say {
  return {
    product: 'Alpha',
    when: (moment) => moment,
    size: (bytes) => `${bytes} B`,
    step: (name) => stepWord(name, locale),
    code: (code, params) => codeText(locale, code, params),
  }
}

const RED: Findings = {
  steps: [
    {
      phase: 'main',
      stack: 'pridem-restore',
      name: 'restore_scope',
      status: 'failed',
      reason: { code: 'restore_scope:restore-missing', stack: 'db', expected: 'db.dump' },
      verify: null,
    },
  ],
  doctor_diff: null,
  incomplete: [],
}

describe('DM-406', () => {
  it('test_probe_DM_406_an_install_with_a_restore_red_in_words', () => {
    for (const locale of ['en', 'ru']) {
      const found = outcomeOf('install', 'red', RED, say(locale))
      expect(found?.text.key).toBe('outcome.red.step')
      const params = found?.text.params ?? {}
      expect(params['step']).toBe(stepWord('restore_scope', locale))
      expect(params['step']).not.toBe('restore_scope')
      const reason = String(params['reason'])
      expect(reason).toContain('db')
      expect(reason).toContain('db.dump')
      expect(reason).not.toContain('restore-missing')
    }
    // the pair: a code no catalog knows -- the step alone, no made-up words
    const unknown = structuredClone(RED)
    const first = unknown.steps[0]
    if (first?.reason) first.reason['code'] = 'restore_scope:no-such-code'
    expect(outcomeOf('install', 'red', unknown, say('en'))?.text.key).toBe('outcome.red.plain')
  })
})
