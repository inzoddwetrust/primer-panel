import { describe, expect, it } from 'vitest'
import { doctorRows, factsText, outcomeOf, type Say } from './outcome'
import type { Findings } from './run'

// The outcome of a run by the facts of its steps (DM-229), each verb's facts
// written out as the machine v0.1.13 writes them.

const SAY: Say = {
  product: 'Alpha',
  when: (moment) => `<${moment}>`,
  size: (bytes) => `${bytes} B`,
  step: (name) => `[${name}]`,
  code: (code, params) => (code === 'known:code' ? `words ${JSON.stringify(params)}` : null),
}

function findings(extra: Partial<Findings> = {}): Findings {
  return { steps: [], doctor_diff: null, incomplete: [], ...extra }
}
function step(name: string, verify: Record<string, unknown> | null, status = 'ok') {
  return { phase: 'p', stack: 's', name, status, reason: null, verify }
}

describe('the outcome of a run by its facts', () => {
  it('of a check: behind the branch, clean, or what would be done', () => {
    const behind = findings({
      doctor_diff: [{ stack: 'shop', name: 'fetch_root', code: 'fetch_root:fetch', ref: 'dev' }],
    })
    expect(outcomeOf('doctor', 'incomplete', behind, SAY)).toEqual({
      look: 'half',
      title: { key: 'outcome.doctor_behind.title' },
      text: { key: 'outcome.doctor_behind.text', params: { ref: 'dev', product: 'Alpha' } },
      link: { to: 'server', text: { key: 'outcome.doctor_behind.link' } },
    })
    expect(outcomeOf('doctor', 'green', findings({ doctor_diff: [] }), SAY)?.title.key).toBe(
      'outcome.doctor_clean.title',
    )
    const other = findings({
      doctor_diff: [
        { stack: 'shop', name: 'nginx', code: 'nginx:render' },
        { stack: 'shop', name: 'nginx', code: 'nginx:reload' },
        { stack: 'shop', name: 'timers', code: 'timers:install' },
      ],
    })
    expect(outcomeOf('doctor', 'incomplete', other, SAY)?.text).toEqual({
      key: 'outcome.doctor_diff.text',
      params: { list: '[nginx], [timers]' },
    })
    // no diff at all (not a check's verdict): no outcome made up
    expect(outcomeOf('doctor', 'green', findings(), SAY)).toBeNull()
  })

  it('of a renewal: until when, only when the fact says it is not due', () => {
    const fine = findings({
      steps: [step('ssl_renew', { cert_expires: '2027-02-17T00:00:00Z', renew_due: false })],
    })
    expect(outcomeOf('ssl renew', 'green', fine, SAY)?.text).toEqual({
      key: 'outcome.ssl_fine.text',
      params: { date: '<2027-02-17T00:00:00Z>' },
    })
    const due = findings({
      steps: [step('ssl_renew', { cert_expires: '2027-02-17T00:00:00Z', renew_due: true })],
    })
    expect(outcomeOf('ssl renew', 'green', due, SAY)).toBeNull()
    const failed = findings({
      steps: [step('ssl_renew', { cert_expires: 'x', renew_due: false }, 'failed')],
    })
    expect(outcomeOf('ssl renew', 'incomplete', failed, SAY)).toBeNull()
  })

  it('of a backup: off, copied with sizes and where, or no databases', () => {
    const off = findings({ steps: [step('backup_scope', { policy: 'disabled' })] })
    expect(outcomeOf('backup', 'green', off, SAY)).toEqual({
      look: 'half',
      title: { key: 'outcome.backup_off.title' },
      text: { key: 'outcome.backup_off.text' },
      link: { to: 'passport', text: { key: 'outcome.backup_off.link' } },
    })
    const made = findings({
      steps: [
        step('backup_scope', { dumped: ['shop', 'store'], no_database: [] }),
        step('db_dump', { stack: 'shop', path: '/opt/pridem/backups/r1/shop.dump', bytes: 10 }),
        step('db_dump', { stack: 'store', path: '/opt/pridem/backups/r1/store.dump', bytes: 20 }),
      ],
    })
    expect(outcomeOf('backup', 'green', made, SAY)).toEqual({
      look: 'ok',
      title: { key: 'outcome.copied.title', params: { list: 'shop · 10 B, store · 20 B' } },
      text: { key: 'outcome.copied.text', params: { dir: '/opt/pridem/backups/r1' } },
      link: null,
    })
    const none = findings({
      steps: [step('backup_scope', { dumped: [], no_database: ['shop'] })],
    })
    expect(outcomeOf('backup', 'green', none, SAY)?.title.key).toBe('outcome.no_bases.title')
    const copy = findings({
      steps: [step('db_dump', { stack: 'shop', path: '/b/r2/shop.dump', bytes: 5 })],
    })
    expect(outcomeOf('db dump', 'green', copy, SAY)?.text.params).toEqual({ dir: '/b/r2' })
  })

  it('of a machine update: it stood already, or it was put', () => {
    const stood = findings({ steps: [step('release', { tag: 'v0.1.13', current: true })] })
    expect(outcomeOf('self-update', 'green', stood, SAY)?.title).toEqual({
      key: 'outcome.machine_stood.title',
      params: { tag: 'v0.1.13' },
    })
    const put = findings({ steps: [step('release', { tag: 'v0.1.13', current: false })] })
    expect(outcomeOf('self-update', 'green', put, SAY)?.title.key).toBe('outcome.machine_put.title')
  })

  it('of an install, update or deploy that changed nothing: it stands already (DM-252)', () => {
    for (const verb of ['install', 'update', 'deploy']) {
      expect(outcomeOf(verb, 'green', findings({ acted: [] }), SAY)?.title.key, verb).toBe(
        'outcome.stood.title',
      )
    }
    // something acted, or a machine before DM-250 -- not said so
    const acted = findings({ acted: ['alpha/up'] })
    expect(outcomeOf('update', 'green', acted, SAY)?.title.key).not.toBe('outcome.stood.title')
    expect(outcomeOf('update', 'green', findings(), SAY)?.title.key).not.toBe('outcome.stood.title')
    expect(outcomeOf('doctor', 'green', findings({ acted: [] }), SAY)?.title.key).not.toBe(
      'outcome.stood.title',
    )
  })

  it('of a red run: where it stopped and why, in the words of its code (DM-238)', () => {
    const red = (reason: Record<string, unknown> | null) =>
      findings({
        steps: [
          step('fetch_root', {}),
          { phase: 'p', stack: 's', name: 'build', status: 'failed', reason, verify: null },
        ],
      })
    expect(outcomeOf('update', 'red', red({ code: 'known:code', path: '/x' }), SAY)).toEqual({
      look: 'bad',
      title: { key: 'outcome.red.title' },
      text: {
        key: 'outcome.red.step',
        params: { step: '[build]', reason: 'words {"path":"/x"}' },
      },
      link: null,
    })
    expect(outcomeOf('update', 'red', red({ code: 'other:code' }), SAY)?.text).toEqual({
      key: 'outcome.red.plain',
      params: { step: '[build]' },
    })
    expect(outcomeOf('update', 'red', red(null), SAY)?.text.key).toBe('outcome.red.plain')
    // a red run with no failed step: nothing made up
    expect(outcomeOf('update', 'red', findings(), SAY)).toBeNull()
  })

  it('of a renewal: renewed, too early, or the end alone (DM-238)', () => {
    const renewal = (renewed: unknown) =>
      findings({
        steps: [
          step('ssl_renew', {
            cert_expires: '2027-02-17T00:00:00Z',
            renew_due: false,
            ...(renewed === undefined ? {} : { renewed }),
          }),
        ],
      })
    expect(outcomeOf('ssl renew', 'green', renewal(true), SAY)?.title.key).toBe(
      'outcome.ssl_renewed.title',
    )
    expect(outcomeOf('ssl renew', 'green', renewal(false), SAY)?.title.key).toBe(
      'outcome.ssl_early.title',
    )
    expect(outcomeOf('ssl renew', 'green', renewal(undefined), SAY)?.title.key).toBe(
      'outcome.ssl_fine.title',
    )
  })

  it('is none for a verb it does not know, or no verdict', () => {
    // changed by DM-238: a red run says where it stopped (the test above)
    expect(outcomeOf('gc', 'green', findings(), SAY)).toBeNull()
    expect(outcomeOf('doctor', 'green', null, SAY)).toBeNull()
    expect(outcomeOf('doctor', null, findings({ doctor_diff: [] }), SAY)).toBeNull()
  })
})

describe('the steps of a check and the facts as text', () => {
  it('are the report of the check, and the facts line by line', () => {
    const found = findings({
      doctor_diff: [{ stack: 'shop', name: 'fetch_root', code: 'fetch_root:fetch' }],
      steps: [step('release', { tag: 'v0.1.13' }), step('quiet', null)],
    })
    // changed by DM-238: each finding with the words of its code and values
    expect(doctorRows(found)).toEqual([
      { stack: 'shop', name: 'fetch_root', code: 'fetch_root:fetch', words: null },
    ])
    const valued = findings({
      doctor_diff: [{ stack: 'shop', name: 'nginx', code: 'known:code', diff: 'a -> b' }],
    })
    expect(doctorRows(valued, SAY.code)).toEqual([
      {
        stack: 'shop',
        name: 'nginx',
        code: 'known:code',
        words: 'words {"diff":"a -> b"}',
      },
    ])
    expect(doctorRows(null)).toEqual([])
    expect(factsText(found)).toBe('- p/s/release: {"tag":"v0.1.13"}')
    expect(factsText(null)).toBe('')
  })
})
