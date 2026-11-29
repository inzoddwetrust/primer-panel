import { describe, expect, it } from 'vitest'
import {
  certificateDue,
  compareVersions,
  containerActs,
  entryActs,
  newerMachines,
  serverBoard,
  shortRelease,
  type Copy,
  type Known,
  type Releases,
} from './actions'
import type { FleetServer } from './fleet'
import type { Button } from './server'

// The rules of the server's actions (DM-229), written out: by the role, by
// what stands, by the person's rights; each window's arguments literally.

const NOW = new Date('2026-11-29T12:00:00Z')

function button(verb: string, extra: Partial<Button> = {}): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name: 'never',
    destructive_options: {},
    sure_below: null,
    ...extra,
  }
}
const MACHINE = button('self-update', {
  schema: {
    type: 'object',
    properties: { tag: { type: 'string', enum: ['v0.1.11', 'v0.1.12', 'v0.1.13'] } },
  },
})
const EVERY = [
  'doctor',
  'start',
  'stop',
  'restart',
  'install',
  'update',
  'deploy',
  'rollback',
  'reinstall',
  'destroy',
  'db',
  'backup',
  'seed',
  'gc',
  'ssl',
].map((verb) => button(verb))

function server(extra: Partial<FleetServer> = {}): FleetServer {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'p', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: null,
    machine_version: '0.1.12',
    machine_release: '0.1.13',
    verdict: null,
    stacks: [
      {
        stack: 'shop',
        release: '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708',
        services: [],
        entries: [
          {
            entry: 'shop',
            persistent: false,
            services: [{ service: 'app', state: 'running', health: 'healthy' }],
          },
          { entry: 'files', persistent: true, services: [] },
        ],
      },
    ],
    health: null,
    ssl: {
      mode: 'letsencrypt',
      expires: '2027-02-17T00:00:00Z',
      renews_from: '2027-01-18T00:00:00Z',
    },
    measured_at: null,
    reasons: [],
    resources: null,
    machine_update: null,
    ...extra,
  }
}

const RELEASES: Releases = {
  root: 'shop',
  current: { release: 'v1.1.0', at: '2026-11-20T10:00:00Z', run_id: 'r1' },
  previous: { release: 'v1.0.0', at: '2026-11-10T10:00:00Z', run_id: 'r2' },
  deployed: ['v1.2.0', 'v1.1.0'],
}
const COPY: Copy = {
  entry: 'shop',
  path: '/opt/pridem/backups/r3/shop.dump',
  bytes: 1048576,
  kind: 'manual',
  at: '2026-11-28T23:10:00Z',
  run_id: 'r3',
}

function known(extra: Partial<Known> = {}): Known {
  return {
    server: server(),
    buttons: [...EVERY, MACHINE],
    releases: RELEASES,
    copies: [COPY],
    branch: 'dev',
    behind: null,
    profiles: null,
    renewFailed: null,
    when: (moment) => `<${moment}>`,
    size: (bytes) => `${bytes} B`,
    now: NOW,
    ...extra,
  }
}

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
  it('are by role: a test server updates, a production one deploys and rolls back', () => {
    expect(ids(known())).toEqual({
      product: ['update', 'seed'],
      server: ['doctor', 'self-update', 'gc'],
      data: ['backup', 'db-dump', 'db-restore'],
      danger: ['reinstall', 'destroy'],
    })
    expect(ids(known({ server: server({ role: 'preview' }) })).product).toEqual(['update', 'seed'])
    expect(ids(known({ server: server({ role: 'prod' }) })).product).toEqual(['deploy', 'rollback'])
  })

  it('offer "Install" alone when nothing stands, and nothing of data or danger', () => {
    expect(ids(known({ server: server({ stacks: [] }) }))).toEqual({
      product: ['install'],
      server: ['doctor', 'self-update', 'gc'],
    })
  })

  it('are inactive, with a phrase, while the stacks of the server are unknown', () => {
    const k = known({ server: server({ stacks: null }) })
    for (const id of [
      'update',
      'seed',
      'backup',
      'db-dump',
      'db-restore',
      'reinstall',
      'destroy',
    ]) {
      expect(act(k, id).off?.key, id).toBe('act.off.no_data')
    }
    expect(act(k, 'doctor').off).toBeNull()
  })

  it('are only those the person has the right for', () => {
    const k = known({ buttons: [button('doctor'), button('restart')] })
    expect(ids(k)).toEqual({ product: [], server: ['doctor'] })
    const board = serverBoard(k).groups.map((g) => g.group)
    expect(board).toEqual(['product', 'server']) // the product's note stays
    expect(serverBoard(k).groups[0]?.acts).toEqual([])
  })

  it('send each its arguments', () => {
    const k = known()
    expect(act(k, 'update').dialog.args(null)).toEqual({})
    expect(act(k, 'self-update').dialog.args('v0.1.13')).toEqual({ tag: 'v0.1.13' })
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
    expect(act(prod, 'deploy').dialog.args('v1.2.0')).toEqual({ ref: 'v1.2.0' })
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

  it('say what a reinstall loses and keeps, by the entries', () => {
    const lines = act(known(), 'reinstall').dialog.lines
    expect(lines).toContainEqual({ key: 'act.why.lost', params: { list: 'shop' } })
    expect(lines).toContainEqual({ key: 'act.why.kept', params: { list: 'files' } })
  })

  it('deploy the newest tag that does not stand, and mark the one that does', () => {
    const k = known({ server: server({ role: 'prod' }) })
    const deploy = act(k, 'deploy')
    expect(deploy.label).toEqual({
      key: 'act.label.deploy',
      params: { product: 'Alpha', tag: 'v1.2.0' },
    })
    expect(deploy.dialog.choice?.initial).toBe('v1.2.0')
    expect(deploy.dialog.choice?.options.map((o) => [o.value, o.hint?.[0]?.key ?? null])).toEqual([
      ['v1.2.0', null],
      ['v1.1.0', 'act.dialog.deploy.current'],
    ])
    const none = known({
      server: server({ role: 'prod' }),
      releases: { ...RELEASES, deployed: [], previous: null },
    })
    expect(act(none, 'deploy').off?.key).toBe('act.off.no_versions')
    expect(act(none, 'rollback').off?.key).toBe('act.off.no_previous')
  })

  it('offer only a newer machine; none newer -- inactive with the version', () => {
    expect(newerMachines(known())).toEqual(['v0.1.13'])
    expect(newerMachines(known({ server: server({ machine_version: '0.1.11' }) }))).toEqual([
      'v0.1.13',
      'v0.1.12',
    ])
    const latest = known({ server: server({ machine_version: '0.1.13' }) })
    expect(newerMachines(latest)).toEqual([])
    expect(act(latest, 'self-update').off).toEqual({
      key: 'act.why.machine_latest',
      params: { version: '0.1.13' },
    })
    const unknown = known({ server: server({ machine_version: null }) })
    expect(act(unknown, 'self-update').off?.key).toBe('act.off.machine_unknown')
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

  it('say the branch and the commit of a test server; the last check behind', () => {
    const update = act(known({ behind: 'dev' }), 'update')
    expect(update.why).toEqual({
      key: 'act.why.update_branch',
      params: { branch: 'dev', commit: '97634c4' },
    })
    expect(update.dialog.lines.map((l) => l.key)).toContain('act.dialog.update.behind')
    const ahead = act(known(), 'update')
    expect(ahead.dialog.lines.map((l) => l.key)).not.toContain('act.dialog.update.behind')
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
  })
})
