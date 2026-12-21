import { describe, expect, it } from 'vitest'
import { button, COPY, EVERY, known, server } from './servers.fixtures'
import {
  certificateDue,
  compareVersions,
  containerActs,
  entryActs,
  serverBoard,
  shortRelease,
  type Known,
} from './actions'

// The rules of the server's actions (DM-229), written out: by the role, by
// what stands, by the person's rights; each window's arguments literally.

function ids(k: Known): Record<string, string[]> {
  return Object.fromEntries(serverBoard(k).groups.map((g) => [g.group, g.acts.map((a) => a.id)]))
}

function act(k: Known, id: string) {
  const found = serverBoard(k)
    .groups.flatMap((g) => g.acts)
    .find((a) => a.id === id)
  if (!found) throw new Error(`no ${id}`)
  return found
}

describe('the actions of a server', () => {
  it('are by role; no update in the actions -- it is at each component (DM-238)', () => {
    // changed by DM-238: "update to the latest code", "deploy" and "update the
    // machine" left the actions for the components' own updates
    // changed by DM-252: a test box rolls back anywhere (the machine's DM-248)
    expect(ids(known())).toEqual({
      product: ['rollback', 'seed'],
      server: ['doctor', 'gc'],
      data: ['backup', 'db-dump', 'db-restore'],
      danger: ['reinstall', 'destroy'],
    })
    expect(ids(known({ server: server({ role: 'preview' }) })).product).toEqual(['seed'])
    expect(ids(known({ server: server({ role: 'prod' }) })).product).toEqual(['rollback'])
    // changed by FIX DM-344: no note of where the update is -- the product's
    // card and the parts' tiles hold it (the mock-up)
    const notes = (role: string) =>
      serverBoard(known({ server: server({ role }) })).groups[0]?.notes.map((n) => n.key)
    expect(notes('test')).toEqual([])
    expect(notes('prod')).toEqual([])
  })

  it('offer "Install" alone when nothing stands, and nothing of data or danger', () => {
    expect(ids(known({ server: server({ stacks: [] }) }))).toEqual({
      product: ['install'],
      server: ['doctor', 'gc'],
    })
  })

  it('are inactive, with a phrase, while the stacks of the server are unknown', () => {
    const k = known({ server: server({ stacks: null }) })
    for (const id of ['seed', 'backup', 'db-dump', 'db-restore', 'reinstall', 'destroy']) {
      expect(act(k, id).off?.key, id).toBe('act.off.no_data')
    }
    expect(act(k, 'doctor').off).toBeNull()
  })

  it('are only those the person has the right for', () => {
    const k = known({ buttons: [button('doctor'), button('restart')] })
    // changed by FIX DM-344: the product's group had a note alone -- gone
    expect(ids(k)).toEqual({ server: ['doctor'] })
    const board = serverBoard(k).groups.map((g) => g.group)
    expect(board).toEqual(['server'])
  })

  it('send each its arguments', () => {
    const k = known()
    expect(act(k, 'db-dump').dialog.args('files')).toEqual({ action: 'dump', stack: 'files' })
    expect(act(k, 'db-restore').dialog.args(COPY.path)).toEqual({
      action: 'restore',
      stack: 'shop',
      dump: COPY.path,
      confirm: 'alpha-test',
    })
    expect(act(k, 'reinstall').dialog.args(null)).toEqual({ confirm: 'alpha-test' })
    expect(act(k, 'destroy').dialog.args(null)).toEqual({ confirm: 'alpha-test' })
    const prod = known({ server: server({ role: 'prod' }) })
    expect(act(prod, 'rollback').dialog.args(null)).toEqual({})
  })

  it('make dangerous what loses data, and only that', () => {
    const k = known()
    const dangerous = serverBoard(k)
      .groups.flatMap((g) => g.acts)
      .filter((a) => a.dialog.dangerous)
      .map((a) => a.id)
    expect(dangerous).toEqual(['db-restore', 'reinstall', 'destroy'])
  })

  it('copy the databases the machine says there are, each chosen, all at first (DM-238)', () => {
    const entries = (database: (boolean | null | undefined)[]) =>
      server({
        stacks: [
          {
            stack: 'shop',
            release: null,
            services: [],
            entries: database.map((db, i) => ({
              entry: `e${i}`,
              persistent: false,
              services: [],
              ...(db === undefined ? {} : { database: db }),
            })),
          },
        ],
      })
    const dump = (k: Known) => act(k, 'db-dump')
    const with3 = known({ server: entries([true, false, true]) })
    expect(dump(with3).dialog.many).toBe(true)
    expect(dump(with3).dialog.choice?.options.map((o) => o.value)).toEqual(['e0', 'e2'])
    expect(dump(with3).dialog.args('e2')).toEqual({ action: 'dump', stack: 'e2' })
    // a machine that does not say it: every entry, as before
    expect(
      dump(known({ server: entries([undefined, undefined]) })).dialog.choice?.options.map(
        (o) => o.value,
      ),
    ).toEqual(['e0', 'e1'])
    // none has one: inactive, saying so
    expect(dump(known({ server: entries([false, false]) })).off?.key).toBe('act.off.no_bases')
  })

  it('make a window dangerous by the machine mark its button carries (DM-241)', () => {
    // the API gives the mark (`name`, `destructive_options`); the page keeps none
    const marked = known()
    expect(act(marked, 'reinstall').dialog.dangerous).toBe(true)
    expect(act(marked, 'db-restore').dialog.dangerous).toBe(true)
    expect(act(marked, 'db-dump').dialog.dangerous).toBe(false)
    const unmarked = known({ buttons: EVERY.map((b) => ({ ...b, name: 'never' })) })
    expect(act(unmarked, 'reinstall').dialog.dangerous).toBe(false)
    expect(act(unmarked, 'destroy').dialog.dangerous).toBe(false)
    expect(act(unmarked, 'db-restore').dialog.dangerous).toBe(false)
  })

  it('say what a reinstall loses and keeps, by the entries', () => {
    const lines = act(known(), 'reinstall').dialog.lines
    expect(lines).toContainEqual({ key: 'act.why.lost', params: { list: 'shop' } })
    expect(lines).toContainEqual({ key: 'act.why.kept', params: { list: 'files' } })
  })

  it('offer the certificate only when due or when the timer failed', () => {
    const far = known()
    expect(certificateDue(far)).toBe(false)
    expect(ids(far).server).not.toContain('ssl')
    const due = known({ now: new Date('2027-01-18T00:00:01Z') })
    expect(certificateDue(due)).toBe(true)
    const close = known({
      server: server({
        ssl: {
          mode: 'letsencrypt',
          expires: '2026-12-05T00:00:00Z',
          renews_from: '2027-01-01T00:00:00Z',
        },
      }),
    })
    expect(certificateDue(close)).toBe(true) // 6 days before its end
    const failed = known({ renewFailed: '2026-11-28T03:00:00Z' })
    expect(certificateDue(failed)).toBe(true)
    expect(act(failed, 'ssl').dialog.args(null)).toEqual({ action: 'renew' })
    const passport = known({
      server: server({
        ssl: { mode: 'provided', expires: '2026-12-01T00:00:00Z', renews_from: null },
      }),
    })
    expect(certificateDue(passport)).toBe(false)
  })

  it('ask samples by profile when they are known, and to find them out when not', () => {
    expect(act(known(), 'seed').dialog.args(null)).toEqual({ list_: true })
    const k = known({ profiles: [{ entry: 'shop', profile: 'demo' }] })
    const seed = act(k, 'seed')
    expect(seed.dialog.args(seed.dialog.choice?.initial ?? null)).toEqual({
      stack: 'shop',
      profile: 'demo',
    })
  })
})

describe('the buttons of an entry and a container', () => {
  const k = known()
  const entry = (states: string[]) => ({
    entry: 'shop',
    persistent: false,
    services: states.map((state, i) => ({ service: `c${i}`, state, health: 'none' })),
  })

  it('go by the state', () => {
    const verbs = (state: string) =>
      containerActs(k, entry([state]), { service: 'c0', state, health: 'none' }).map((a) => a.verb)
    expect(verbs('running')).toEqual(['restart', 'stop'])
    expect(verbs('restarting')).toEqual(['restart', 'stop'])
    for (const state of ['exited', 'created', 'dead', 'absent'])
      expect(verbs(state)).toEqual(['start'])
    for (const state of ['paused', 'removing']) expect(verbs(state)).toEqual([])
    expect(entryActs(k, entry(['running', 'exited'])).map((a) => a.verb)).toEqual([
      'restart',
      'stop',
    ])
    expect(entryActs(k, entry(['exited', 'dead'])).map((a) => a.verb)).toEqual(['start'])
    expect(entryActs(k, { entry: 'shop', persistent: false, services: null })).toEqual([])
  })

  it('send the entry as `stack`, and the service', () => {
    const [restart] = containerActs(k, entry(['running']), {
      service: 'c0',
      state: 'running',
      health: 'none',
    })
    expect(restart?.dialog.args(null)).toEqual({ stack: 'shop', service: 'c0' })
    const [whole] = entryActs(k, entry(['running']))
    expect(whole?.dialog.args(null)).toEqual({ stack: 'shop' })
  })

  it('warn of a stop on prod only', () => {
    const prod = known({ server: server({ role: 'prod' }) })
    const stop = (kk: Known) =>
      containerActs(kk, entry(['running']), { service: 'c0', state: 'running', health: 'none' })[1]
    expect(stop(prod)?.dialog.warn?.key).toBe('act.dialog.stop.prod')
    expect(stop(k)?.dialog.warn).toBeNull()
  })

  it('need the right for their verb', () => {
    const none = known({ buttons: [button('doctor')] })
    expect(
      containerActs(none, entry(['running']), { service: 'c0', state: 'running', health: 'none' }),
    ).toEqual([])
  })
})

describe('the helpers', () => {
  it('compare versions by their numbers', () => {
    expect(compareVersions('v0.1.13', '0.1.12')).toBeGreaterThan(0)
    expect(compareVersions('v0.1.9', '0.1.10')).toBeLessThan(0)
    expect(compareVersions('v0.1.13', '0.1.13')).toBe(0)
    expect(shortRelease('97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708')).toBe('97634c4')
    expect(shortRelease('v4.2.0')).toBe('v4.2.0')
    expect(shortRelease('fedcba987654')).toBe('fedcba9') // DM-238: a brand's 12 signs
  })
})
