import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import ServerView from './views/ServerView.vue'
import { page } from './testing'
import { heldAt, sameValue, serviceAt } from './components'
import type { Me } from './stores/me'
import type { Button } from './server'
import type { Shown } from './passport'
import type { Components } from './fleet'

// Probes of DM-375 (the Panel's side of the machine's DM-354, contract 1
// v1.19): a part of a test server on a commit -- a package's
// `packages.<slot>.commit` and a service's `services.<stack>.commit`. The
// names are neutral (the owner's rule): the product `shop`, its service
// `pay`, the brand slot `skin`.

const P = '/api/v1/servers/s1'
const SKIN = 'ceaf412abcd1' + '0'.repeat(28)
const PAY = '9b1d07e5f2a4' + '1'.repeat(28)

function me(): Me {
  return {
    user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
    is_superadmin: false,
    projects: [
      {
        project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
        is_admin: false,
        permissions: ['passport', 'deploy_test'],
      },
    ],
    panel_grants: [],
  }
}

function stack(name: string, release: string) {
  return {
    stack: name,
    release,
    services: [],
    entries: [
      {
        entry: name,
        persistent: false,
        services: [{ service: 'app', state: 'running', health: 'healthy' }],
      },
    ],
  }
}

// a package on a commit, of the form the Panel reads a snapshot by
const ON_A_COMMIT: Components['brand'][number] = {
  slot: 'skin',
  repo: 'shop-skin',
  ref: SKIN,
  kind: 'commit',
  release: 'shop-skin@' + SKIN.slice(0, 12),
  remote: { tags: [] },
}

// the box's snapshot: the package and the service on their commits
function head() {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-23T10:00:00Z',
    machine_version: '0.1.33',
    machine_release: '0.1.33',
    verdict: null,
    stacks: [stack('shop', 'v1.0.0'), stack('pay', PAY)],
    health: null,
    ssl: null,
    measured_at: '2026-12-23T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.33' },
      product: {
        stack: 'shop',
        release: 'v1.0.0',
        ref: 'v1.0.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      brand: [ON_A_COMMIT],
      services: [
        {
          stack: 'pay',
          release: PAY,
          locked: 'v0.8.0',
          tried: true,
          by_passport: true,
          newest: '0.9.1',
        },
      ],
    },
  }
}

function passport(): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['product', 'ref'], value: 'v1.0.0' },
      { path: ['packages', 'skin'], value: { repo: 'git@x:o/skin.git', commit: SKIN } },
      { path: ['services', 'pay', 'commit'], value: PAY },
    ],
    secrets: [],
    tls: [],
    rules: [],
    problems: [],
    apply: { version: 7, state: 'applied' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: 'k',
  }
}

const UPDATE: Button = {
  verb: 'update',
  preset: {},
  schema: { type: 'object', properties: {} },
  positionals: [],
  sure: false,
  name: 'never',
  destructive_options: {},
  sure_below: null,
}

async function card() {
  return page(ServerView, { serverId: 's1' }, me(), {
    [`GET ${P}`]: head(),
    [`GET ${P}/runs`]: [],
    [`GET ${P}/commands`]: [],
    [`GET ${P}/verbs`]: [UPDATE],
    [`GET ${P}/passport`]: passport(),
    [`GET ${P}/passport/changes`]: {
      version: 7,
      applied: 7,
      state: 'applied',
      changes: [],
      running: null,
      reached: {},
    },
    [`POST ${P}/declared`]: { ref: 'v1.0.0', state: 'read', fact: null, run_id: 'r1' },
    [`PUT ${P}/passport/field`]: { version: 8 },
    [`POST ${P}/passport/apply`]: { id: 'c1', verb: 'update', state: 'queued', run_id: null },
  })
}

afterEach(() => window.localStorage.clear())

describe('DM-375', () => {
  it('test_probe_DM_375_parts_on_a_commit_shown', async () => {
    // The package and the service on their commits read and shown, each by
    // its short hash (7 signs), never by the whole commit; the service says
    // the passport holds it. The pair: the product on its tag shows the tag.
    const { wrapper } = await card()
    const skin = wrapper.get('[data-test="row-skin"]').text()
    expect(skin).toContain(SKIN.slice(0, 7))
    expect(skin).not.toContain(SKIN.slice(0, 12))
    expect(wrapper.get('[data-test="hash-packages"]').text()).toBe(SKIN.slice(0, 7))
    expect(wrapper.get('[data-test="note-pay"]').text()).toContain(PAY.slice(0, 7))
    expect(wrapper.get('[data-test="comp-pay"]').text()).toContain('held by the passport')
    expect(wrapper.get('[data-test="comp-pay"]').text()).not.toContain(PAY)
    expect(wrapper.get('[data-test="note-shop"]').text()).toContain('v1.0.0')
  })

  it('test_probe_DM_375_service_up_off_its_commit', async () => {
    // "↑" of a service the passport holds on a commit: the version chosen
    // goes into the passport as the whole `services.<stack>` -- the commit
    // goes with it (a service is exactly one of version and commit), then one
    // apply. The pair: the field of the passport the edit is checked against
    // is the mapping of its leaves -- the same one is not written again.
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-update-pay"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="version-newest"] input').setValue(true)
    await wrapper.get('[data-test="update-go"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['services', 'pay'], value: { version: '0.9.1' } },
    ])
    expect(
      asked.filter((a) => a.method === 'POST' && a.path === `${P}/passport/apply`),
    ).toHaveLength(1)
  })

  it('test_probe_DM_375_service_kept_as_it_stands', () => {
    // What a service is kept at goes into the passport as it runs: a commit
    // as a commit, a version as a version (no `v`). What the passport holds
    // at `services.<stack>` is the mapping of its leaves, whatever the order.
    expect(serviceAt('pay', PAY)).toEqual({ path: ['services', 'pay'], value: { commit: PAY } })
    expect(serviceAt('pay', 'v0.9.0')).toEqual({
      path: ['services', 'pay'],
      value: { version: '0.9.0' },
    })
    expect(serviceAt('pay', PAY.slice(0, 12))).toEqual({
      path: ['services', 'pay'],
      value: { version: PAY.slice(0, 12) },
    })
    const fields = passport().fields
    expect(heldAt(fields, ['services', 'pay'])).toEqual({ commit: PAY })
    expect(heldAt(fields, ['product', 'ref'])).toBe('v1.0.0')
    expect(heldAt(fields, ['services', 'shop'])).toBeUndefined()
    expect(sameValue(heldAt(fields, ['services', 'pay']), { commit: PAY })).toBe(true)
    expect(sameValue(heldAt(fields, ['services', 'pay']), { version: '0.9.1' })).toBe(false)
    expect(sameValue({ a: 1, b: { c: 2 } }, { b: { c: 2 }, a: 1 })).toBe(true)
    expect(sameValue({ a: 1 }, { a: 1, b: 2 })).toBe(false)
  })
})
