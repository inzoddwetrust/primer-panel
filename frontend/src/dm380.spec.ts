import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { askOf, mayMove, type Declared, type DeclaredFact, type Shown } from './passport'
import type { Button } from './server'
import type { Me } from './stores/me'
import { page } from './testing'
import ServerView from './views/ServerView.vue'

// Probes of DM-380: what a branch declares is read anew (the owner's word
// 23.12) -- the passport's page shows the fact held and says it reads anew,
// then the new fact in its place, without a reload; a reading that did not
// go says why; a release and a commit are read as before; the card of a
// server on a branch asks the commands of the commit it stands on itself.
// The names are neutral (the owner's rule): the product `alpha`, its branch
// `deploy-next`.

const P = '/api/v1/servers/s1'
const BRANCH = 'deploy-next'
const OLD = '0123456789abcdef0123456789abcdef01234567'
const NEW = '89abcdef0123456789abcdef0123456789abcdef'
const COMMAND = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'

function fact(commit: string, ...options: string[]): DeclaredFact {
  return {
    services: [{ stack: 'pay', locked: '1.0.0', installed: '1.0.0' }],
    ref: BRANCH,
    commit,
    domains: [{ name: 'frontend', stack: 'alpha', when: null }],
    options: options.map((name) => ({ name, required: false })),
    asked: [],
    params: [],
    verbs: [{ stack: 'alpha', name: 'stats', args: [], roles: null, destructive: false }],
  }
}

function me(): Me {
  return {
    user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
    is_superadmin: false,
    projects: [
      {
        project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
        is_admin: false,
        permissions: ['passport', 'deploy_test', 'project_verbs'],
      },
    ],
    panel_grants: [],
  }
}

// a test server on the branch, at the commit `release`
function head(release: string = OLD) {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-23T10:00:00Z',
    machine_version: '0.1.33',
    machine_release: '0.1.33',
    verdict: null,
    stacks: [{ stack: 'alpha', release, services: [], entries: [] }],
    health: null,
    ssl: null,
    measured_at: '2026-12-23T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.33' },
      product: { stack: 'alpha', release, ref: BRANCH, kind: 'branch', remote: { tags: [] } },
      brand: [],
      services: [],
    },
  }
}

function button(verb: string): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name: 'never',
    destructive_options: {},
    sure_below: null,
  }
}

function passport(): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['product', 'ref'], value: BRANCH },
      { path: ['domains', 'frontend'], value: 'test.alpha.example' },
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

// The answers of `POST .../declared`, one after another (the last repeats).
function answersOf(...said: Declared[]) {
  let at = 0
  return () => {
    const found = said[Math.min(at, said.length - 1)]
    at += 1
    return new Response(JSON.stringify(found))
  }
}

async function open(
  declared: (body: unknown) => Response,
  server: unknown = head(),
  at = '/servers/s1?tab=passport',
  card: Declared | null = { ref: OLD, state: 'read', fact: fact(OLD), run_id: 'r0' },
) {
  const found = await page(
    ServerView,
    { serverId: 's1' },
    me(),
    {
      [`GET ${P}`]: server,
      [`GET ${P}/runs`]: [],
      [`GET ${P}/commands`]: [],
      [`GET ${P}/verbs`]: [button('verb'), button('update')],
      [`GET ${P}/key-wait`]: null,
      [`GET ${P}/backups`]: { store: true, own: [], others: [] },
      [`GET ${P}/tags`]: { tags: ['v1.0.0'], live: true, said: null },
      [`GET ${P}/declared`]: card,
      [`GET ${P}/passport`]: passport(),
      [`POST ${P}/declared`]: declared,
      [`GET ${P}/passport/changes`]: {
        version: 7,
        applied: 7,
        state: 'applied',
        changes: [],
        running: null,
      },
    },
    at,
  )
  await flushPromises()
  return found
}

function posts(asked: { method: string; path: string; body: unknown }[]): unknown[] {
  return asked.filter((a) => a.method === 'POST' && a.path === `${P}/declared`).map((a) => a.body)
}

afterEach(() => {
  vi.useRealTimers()
  window.localStorage.clear()
})

describe('DM-380', () => {
  it('test_probe_DM_380_branch_read_anew', async () => {
    // The page of a server on a branch opens with the fact held and says it
    // reads anew; it asked `fresh` once, then follows the reading -- no other
    // `fresh`. The pair: what the fact held declares is on the page.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const reading: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: fact(OLD),
      run_id: 'r1',
      again: { command_id: COMMAND, state: 'reading', why: null },
    }
    const { wrapper, asked } = await open(answersOf(reading))
    expect(wrapper.get('[data-test="declared-again"]').text()).toContain(BRANCH)
    expect(wrapper.find('[data-test="option-meeting"]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(posts(asked)).toEqual([
      { ref: BRANCH, fresh: true },
      { ref: BRANCH, follow: COMMAND },
    ])
  })

  it('test_probe_DM_380_fresh_fact_replaces', async () => {
    // The new fact comes: the page shows what it declares in place of the
    // old -- a new option to turn on -- and the mark goes, without a reload.
    // A reading anew that did not go: the fact held stays, the mark says why.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const reading: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: fact(OLD),
      run_id: 'r1',
      again: { command_id: COMMAND, state: 'reading', why: null },
    }
    const done: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: fact(NEW, 'meeting'),
      run_id: 'r2',
      again: { command_id: COMMAND, state: 'read', why: null },
    }
    const { wrapper } = await open(answersOf(reading, done))
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(wrapper.find('[data-test="option-meeting"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="declared-again"]').exists()).toBe(false)
    const failed: Declared = {
      ...reading,
      again: {
        command_id: COMMAND,
        state: 'failed',
        why: { code: 'command-refused', refusal: 'box-busy' },
      },
    }
    const red = await open(answersOf(reading, failed))
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    const said = red.wrapper.get('[data-test="declared-again-failed"]').text()
    expect(said).toContain(BRANCH)
    expect(said).toContain('the server refused it')
    expect(red.wrapper.find('[data-test="option-meeting"]').exists()).toBe(false)
  })

  it('test_probe_DM_380_release_and_commit_as_before', () => {
    // A release and a whole commit are asked as before -- never `fresh`; a
    // ref that may move is, on the page's opening alone.
    for (const ref of ['v1.2.0', '1.2.0', OLD]) {
      expect(mayMove(ref)).toBe(false)
      expect(askOf(ref, true, null)).toEqual({ ref })
    }
    expect(askOf(BRANCH, true, null)).toEqual({ ref: BRANCH, fresh: true })
    expect(askOf(BRANCH, false, null)).toEqual({ ref: BRANCH })
    const going: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: null,
      run_id: null,
      again: { command_id: COMMAND, state: 'reading', why: null },
    }
    expect(askOf(BRANCH, false, going)).toEqual({ ref: BRANCH, follow: COMMAND })
    expect(askOf('other', false, going)).toEqual({ ref: 'other' })
  })

  it('test_probe_DM_380_card_same_rule', async () => {
    // The card of a server on a branch at a commit not read yet asks its
    // commands itself, as the card opens -- the block of the product's
    // commands comes by itself (the dispatcher's П2, a test server on a branch). The pair: a
    // server on a tag with none read -- the person's button, as before.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const absent: Declared = { ref: NEW, state: 'absent', fact: null, run_id: null }
    let gets = 0
    const card = () => {
      gets += 1
      const said: Declared =
        gets === 1 ? absent : { ref: NEW, state: 'read', fact: fact(NEW), run_id: 'r3' }
      return new Response(JSON.stringify(said))
    }
    const reading: Declared = { ref: NEW, state: 'reading', fact: null, run_id: null }
    const found = await page(
      ServerView,
      { serverId: 's1' },
      me(),
      {
        [`GET ${P}`]: head(NEW),
        [`GET ${P}/runs`]: [],
        [`GET ${P}/commands`]: [],
        [`GET ${P}/verbs`]: [button('verb')],
        [`GET ${P}/key-wait`]: null,
        [`GET ${P}/backups`]: { store: true, own: [], others: [] },
        [`GET ${P}/declared`]: card,
        [`POST ${P}/declared`]: reading,
      },
      '/projects',
    )
    await flushPromises()
    expect(posts(found.asked)).toEqual([{ ref: NEW }])
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(found.wrapper.find('[data-test="group-commands"]').exists()).toBe(true)
    const onTag = head(NEW)
    onTag.components.product = { ...onTag.components.product, kind: 'tag' }
    const tag = await open(answersOf(reading), onTag, '/projects', absent)
    expect(posts(tag.asked)).toEqual([])
    expect(tag.wrapper.find('[data-test="commands-read"]').exists()).toBe(true)
  })

  it('test_probe_DM_380_update_window_says_reading', async () => {
    // The window of an update, a branch chosen: while it is read anew, what
    // comes with it is of its last reading, marked so; the new reading --
    // what comes by it, no mark. A reading that did not go -- the mark says
    // why, what comes stays of the last reading.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const reading: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: fact(OLD),
      run_id: 'r1',
      again: { command_id: COMMAND, state: 'reading', why: null },
    }
    const done: Declared = {
      ref: BRANCH,
      state: 'read',
      fact: { ...fact(NEW), services: [{ stack: 'pay', locked: '1.1.0', installed: '1.0.0' }] },
      run_id: 'r2',
      again: { command_id: COMMAND, state: 'read', why: null },
    }
    const choose = async (declared: (body: unknown) => Response) => {
      const found = await open(declared, head(), '/projects')
      await found.wrapper.get('[data-test="button-update-alpha"]').trigger('click')
      await flushPromises()
      await found.wrapper.get('[data-test="version-branch"] input').setValue(true)
      await flushPromises()
      return found
    }
    const { wrapper, asked } = await choose(answersOf(reading, done))
    expect(wrapper.get('[data-test="update-again"]').text()).toContain(BRANCH)
    expect(wrapper.get('[data-test="comes-pay"]').text()).toContain('stays')
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(wrapper.find('[data-test="update-again"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="comes-pay"]').text()).toContain('1.1.0')
    expect(posts(asked)).toEqual([
      { ref: BRANCH, fresh: true },
      { ref: BRANCH, follow: COMMAND },
    ])
    const failed: Declared = {
      ...reading,
      again: { command_id: COMMAND, state: 'failed', why: { code: 'command-expired' } },
    }
    const red = await choose(answersOf(reading, failed))
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    const said = red.wrapper.get('[data-test="update-again-failed"]').text()
    expect(said).toContain('the server did not take it in time')
    expect(red.wrapper.get('[data-test="comes-pay"]').text()).toContain('stays')
  })
})
