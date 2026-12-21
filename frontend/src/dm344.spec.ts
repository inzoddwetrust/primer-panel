import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import ServerView from './views/ServerView.vue'
import { API_CLIENT } from './api/client'
import { RUNTIME_CONFIG } from './config-key'
import { createPanelI18n } from './i18n'
import { createPanelRouter } from './router'
import { STREAM } from './run'
import { useMeStore, type Me } from './stores/me'
import { fakeApi, type Answer } from './testing'
import type { Button } from './server'
import type { Shown } from './passport'
import { laterKey } from './updates'

// Probes of DM-344 (the server's page by the approved mock-up): the passport a
// tab of the page, one update however it is pressed, nothing asked of the
// machine by opening the page, "Later" kept, the update said in words. The
// names are neutral (the owner's rule): the product `shop`, its part `pay`.

const U = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'
const P = `/api/v1/servers/${U}`
const RUN = '2026-12-21T10:00:00Z-ab12'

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

function stack(name: string) {
  return {
    stack: name,
    release: 'v1.0.7',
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

function head() {
  return {
    id: U,
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-21T10:00:00Z',
    machine_version: '0.1.30',
    machine_release: '0.1.30',
    verdict: null,
    stacks: [stack('shop'), stack('pay')],
    health: null,
    ssl: null,
    measured_at: '2026-12-21T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.30' },
      product: {
        stack: 'shop',
        release: 'v1.0.7',
        ref: 'v1.0.7',
        kind: 'tag',
        remote: { tags: [{ tag: 'v1.0.8' }, { tag: 'v1.0.7' }] },
      },
      brand: [],
      services: [{ stack: 'pay', release: '0.9.1', locked: '0.9.0', tried: true, newest: '0.9.1' }],
    },
  }
}

function passport(): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['server', 'role'], value: 'test' },
      { path: ['product', 'ref'], value: 'v1.0.7' },
      { path: ['domains', 'frontend'], value: 'shop.example' },
      { path: ['params', 'shop', 'CURRENCY'], value: 'uah' },
    ],
    secrets: [{ stack: 'pay', key: 'CONNECTIONS', state: 'set', value: 'x' }],
    tls: [],
    rules: [],
    problems: [],
    apply: { version: 7, state: 'applied' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: 'k',
  }
}

function changes(extra: Record<string, unknown> = {}) {
  return { version: 7, applied: 7, state: 'applied', changes: [], running: null, ...extra }
}

const FACT = {
  ref: 'v1.0.8',
  commit: null,
  domains: [],
  options: [],
  asked: [],
  params: [],
  verbs: [],
}

// The lines a stream sends: the page's listeners, by kind.
interface Streams {
  opened: string[]
  send: (kind: string, data: unknown) => void
}

async function card(answers: Record<string, Answer> = {}, at = `/servers/${U}`) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useMeStore().me = me()
  const router = createPanelRouter(createMemoryHistory())
  await router.push(at)
  const api = fakeApi({
    [`GET ${P}`]: head(),
    [`GET ${P}/runs`]: [],
    [`GET ${P}/commands`]: [],
    [`GET ${P}/verbs`]: [button('update')],
    [`GET ${P}/passport`]: passport(),
    [`GET ${P}/passport/changes`]: changes(),
    [`GET ${P}/tags`]: { tags: ['v1.0.8', 'v1.0.7'], live: true, said: null },
    [`POST ${P}/declared`]: { ref: 'v1.0.8', state: 'read', fact: FACT, run_id: 'r1' },
    [`PUT ${P}/passport/field`]: { version: 8 },
    [`POST ${P}/passport/apply`]: { id: 'c1', verb: 'update', state: 'queued', run_id: null },
    ...answers,
  })
  const listeners = new Map<string, (event: MessageEvent<string>) => void>()
  const streams: Streams = {
    opened: [],
    send: (kind, data) => listeners.get(kind)?.({ data: JSON.stringify(data) } as MessageEvent),
  }
  const wrapper = mount(ServerView, {
    props: { serverId: U },
    global: {
      plugins: [pinia, router, createPanelI18n()],
      provide: {
        [API_CLIENT as symbol]: api.client,
        [RUNTIME_CONFIG as symbol]: { apiOrigin: 'https://api.example.com' },
        [STREAM as symbol]: (url: string) => {
          streams.opened.push(url)
          return {
            addEventListener: (kind: string, listener: (e: MessageEvent<string>) => void) =>
              listeners.set(kind, listener),
            close: () => undefined,
          }
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, asked: api.asked, router, streams }
}

const posts = (asked: { method: string; path: string }[], path: string) =>
  asked.filter((a) => a.method === 'POST' && a.path === path).length

afterEach(() => window.localStorage.clear())

describe('DM-344', () => {
  it('test_probe_DM_344_passport_is_a_tab', async () => {
    // The page has two tabs: Overview -- the product's card, no key of the
    // passport -- and Passport: every key by part, a block each, named as the
    // passport and the snapshot name it. The pair: the Overview has no block.
    const overview = await card()
    expect(overview.wrapper.find('[data-test="product-card"]').exists()).toBe(true)
    expect(overview.wrapper.find('[data-test^="keys-"]').exists()).toBe(false)
    expect(overview.wrapper.find('[data-test="passport-tab"]').exists()).toBe(false)
    const tab = await card({}, `/servers/${U}?tab=passport`)
    expect(tab.wrapper.find('[data-test="passport-tab"]').exists()).toBe(true)
    expect(tab.wrapper.find('[data-test="product-card"]').exists()).toBe(false)
    const shop = tab.wrapper.get('[data-test="block-shop"]')
    expect(shop.get('summary').text()).toContain('shop')
    expect(shop.find('[data-test="field-params.shop.CURRENCY"]').text()).toContain('CURRENCY')
    expect(shop.find('[data-test="field-params.shop.CURRENCY"]').text()).toContain('uah')
    expect(tab.wrapper.get('[data-test="block-pay"]').text()).toContain('CONNECTIONS')
    expect(tab.wrapper.get('[data-test="block-server"]').text()).toContain('domains.frontend')
  })

  it('test_probe_DM_344_old_address_opens_the_tab', async () => {
    // The old address of the passport opens the server's page on its tab;
    // `?apply=1` -- the Overview with the window. The pair: the page alone
    // is the Overview.
    const { router } = await card()
    await router.push(`/servers/${U}/passport`)
    expect(router.currentRoute.value.name).toBe('server')
    expect(router.currentRoute.value.query['tab']).toBe('passport')
    await router.push(`/servers/${U}`)
    expect(router.currentRoute.value.query['tab']).toBeUndefined()
    const asked = await card({ [`GET ${P}/passport/changes`]: changes() }, `/servers/${U}?apply=1`)
    expect(asked.wrapper.find('[data-test="apply-window"]').exists()).toBe(true)
  })

  it('test_probe_DM_344_page_queues_nothing', async () => {
    // Opening the page asks nothing of the machine: no `declared`, nothing
    // queued. The pair: the Passport tab reads what the version declares, and
    // the update window that of the version chosen.
    const { asked, wrapper } = await card()
    expect(asked.filter((a) => a.method !== 'GET')).toEqual([])
    await wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST' && a.path === `${P}/declared`)).toEqual([
      { method: 'POST', path: `${P}/declared`, body: { ref: 'v1.0.8' } },
    ])
    const tab = await card({}, `/servers/${U}?tab=passport`)
    expect(posts(tab.asked, `${P}/declared`)).toBe(1)
    // a reading queued is no line of the history; an update queued is
    const queued = (id: string, verb: string) => ({
      id,
      verb,
      state: 'queued',
      requested_by: 'me',
      requested_at: '2026-12-21T10:00:00Z',
      run_id: null,
    })
    const history = await card({
      [`GET ${P}/commands`]: [queued('c1', 'declared'), queued('c2', 'update')],
    })
    expect(history.wrapper.find('[data-test="pending-c1"]').exists()).toBe(false)
    expect(history.wrapper.find('[data-test="pending-c2"]').exists()).toBe(true)
  })

  it('test_probe_DM_344_comes_with_it', async () => {
    // The version's `declared` (the machine v0.1.32) says what comes with it:
    // a part that changes "from -> to", one that stays; a part it would put
    // back -- yellow, "Keep X" ticked; kept, the part's version goes into the
    // passport with the product's. The pair: a box that says nothing of it
    // (`services` null) -- no block.
    const services = [
      { stack: 'shop', locked: '1.0.8', installed: '1.0.7' },
      { stack: 'comms', locked: '4.7.0', installed: '4.6.0' },
      { stack: 'skin', locked: '2.0.0', installed: '2.0.0' },
      { stack: 'pay', locked: '0.9.0', installed: '0.9.1' },
    ]
    const { wrapper, asked } = await card({
      [`POST ${P}/declared`]: {
        ref: 'v1.0.8',
        state: 'read',
        fact: { ...FACT, services },
        run_id: 'r1',
      },
    })
    await wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    const comes = wrapper.get('[data-test="update-comes"]')
    expect(comes.find('[data-test="comes-shop"]').exists()).toBe(false)
    expect(comes.get('[data-test="comes-comms"]').text()).toContain('4.6.0 → 4.7.0')
    expect(comes.get('[data-test="comes-skin"]').text()).toContain('stays as it is')
    const back = wrapper.get('[data-test="update-back-pay"]')
    expect(back.text()).toContain('pay would go back from 0.9.1 to 0.9.0')
    expect((back.get('[data-test="keep-pay"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.get('[data-test="update-go"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['product', 'ref'], value: 'v1.0.8' },
      { base: 7, path: ['services', 'pay', 'version'], value: '0.9.1' },
    ])
    // the pair: nothing said of it -- no block, no warning
    const older = await card({
      [`POST ${P}/declared`]: {
        ref: 'v1.0.8',
        state: 'read',
        fact: { ...FACT, services: null },
        run_id: 'r1',
      },
    })
    await older.wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    expect(older.wrapper.find('[data-test="update-comes"]').exists()).toBe(false)
    expect(older.wrapper.find('[data-test^="update-back-"]').exists()).toBe(false)
  })

  it('test_probe_DM_344_one_update', async () => {
    // Update pressed twice -- one command. While an update is queued or going,
    // the card shows how far it is and opens it; nothing more is queued. The
    // pair: no update going, the card offers Update.
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="version-newest"]').text()).toContain('v1.0.8')
    expect(wrapper.get('[data-test="version-current"]').text()).toContain('v1.0.7')
    const go = wrapper.get('[data-test="update-go"]')
    await go.trigger('click')
    await go.trigger('click')
    await flushPromises()
    expect(posts(asked, `${P}/passport/apply`)).toBe(1)
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['product', 'ref'], value: 'v1.0.8' },
    ])
    // the update going: one on the server already -- the card follows it
    const running = { command_id: 'c9', run_id: null }
    const busy = await card({ [`GET ${P}/passport/changes`]: changes({ running }) })
    expect(busy.wrapper.find('[data-test="button-update-shop"]').exists()).toBe(false)
    expect(busy.wrapper.find('[data-test="product-going"]').exists()).toBe(true)
    await busy.wrapper.get('[data-test="product-watch"]').trigger('click')
    await flushPromises()
    expect(busy.wrapper.find('[data-test="update-going"]').exists()).toBe(true)
    expect(busy.asked.filter((a) => a.method !== 'GET')).toEqual([])
  })

  it('test_probe_DM_344_later_no_window', async () => {
    // The passport saved and not applied: the window opens by itself once;
    // "Later" -- this browser keeps the version, the window does not open by
    // itself for it again, the strip stays. The pair: a newer version opens it.
    const pending = changes({
      version: 8,
      applied: 7,
      state: 'pending',
      changes: [{ component: 'product shop', now: 'v1.0.7', will: 'v1.0.8' }],
    })
    const first = await card({ [`GET ${P}/passport/changes`]: pending })
    expect(first.wrapper.find('[data-test="apply-window"]').exists()).toBe(true)
    await first.wrapper.get('[data-test="apply-later"]').trigger('click')
    expect(window.localStorage.getItem(laterKey(U))).toBe('8')
    first.wrapper.unmount()
    const again = await card({ [`GET ${P}/passport/changes`]: pending })
    expect(again.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    const bar = again.wrapper.get('[data-test="apply-bar"]')
    expect(bar.text()).toContain('1 change not applied')
    expect(bar.get('[data-test="apply-open"]').text()).toBe('Apply')
    const newer = await card({ [`GET ${P}/passport/changes`]: { ...pending, version: 9 } })
    expect(newer.wrapper.find('[data-test="apply-window"]').exists()).toBe(true)
  })

  it('test_probe_DM_344_packages_tile', async () => {
    // The brand's tile is named as the passport's section, `packages`; inside
    // it a row a slot, as the snapshot names it, with its commit. The pair:
    // no slot -- no tile.
    const slot = (name: string, commit: string) => ({
      slot: name,
      repo: `shop-${name}`,
      ref: 'main',
      kind: 'branch',
      release: `shop-${name}@${commit}`,
      remote: { tags: [] },
    })
    const branded = head()
    branded.components.brand = [
      slot('skin', 'ceaf412abcd1'),
      slot('texts', '9a8b7c6d5e4f'),
    ] as never
    const { wrapper } = await card({ [`GET ${P}`]: branded })
    const tile = wrapper.get('[data-test="tile-packages"]')
    expect(tile.text()).toContain('packages')
    expect(tile.get('[data-test="tile-slot-skin"]').text()).toBe('skin ceaf412')
    expect(tile.get('[data-test="tile-slot-texts"]').text()).toBe('texts 9a8b7c6')
    const bare = await card()
    expect(bare.wrapper.find('[data-test="tile-packages"]').exists()).toBe(false)
  })

  it('test_probe_DM_344_changes_counted_in_words', async () => {
    // The strip counts the changes not applied -- the passport's version less
    // the one the server applied -- in English: one change, two changes.
    const pending = (version: number) =>
      changes({ version, applied: 7, state: 'pending', changes: [] })
    window.localStorage.setItem(laterKey(U), '9')
    const two = await card({ [`GET ${P}/passport/changes`]: pending(9) })
    expect(two.wrapper.get('[data-test="apply-bar"] b').text()).toBe('2 changes not applied')
    window.localStorage.setItem(laterKey(U), '8')
    const one = await card({ [`GET ${P}/passport/changes`]: pending(8) })
    expect(one.wrapper.get('[data-test="apply-bar"] b').text()).toBe('1 change not applied')
  })

  it('test_probe_DM_344_progress_in_words', async () => {
    // The update going: its steps in words in the window, the card says the
    // step it is on; over -- the result by the verdict. The pair: a red run
    // says nothing changed and the reason in one phrase.
    const running = { command_id: 'c1', run_id: RUN }
    const verdict = (result: string, steps: unknown[]) => ({
      run_id: RUN,
      verdict: { result, exit_code: 0, finished: 'x', verified: true },
      findings: { steps, doctor_diff: null, incomplete: [] },
    })
    const { wrapper, streams } = await card({
      [`GET ${P}/passport/changes`]: changes({ running }),
      [`GET ${P}/runs/${RUN}`]: verdict('green', []),
    })
    expect(streams.opened).toEqual([
      `https://api.example.com/api/v1/streams/servers/${U}/runs/${RUN}`,
    ])
    const line = (seq: number, event: string, name: string, extra = {}) =>
      streams.send('line', {
        seq,
        event,
        phase: 'main',
        stack: 'shop',
        name,
        order: name === 'fetch_root' ? 1 : 2,
        ...extra,
      })
    line(2, 'step_started', 'fetch_root')
    line(3, 'step_finished', 'fetch_root', { status: 'ok' })
    line(4, 'step_started', 'migrate')
    await flushPromises()
    expect(wrapper.get('[data-test="product-going"]').text()).toContain('step 2')
    await wrapper.get('[data-test="product-watch"]').trigger('click')
    await flushPromises()
    const steps = wrapper.get('[data-test="update-steps"]').findAll('li')
    expect(steps).toHaveLength(2)
    expect(steps[0]?.classes()).toContain('done')
    expect(steps[1]?.classes()).toContain('now')
    expect(steps.map((s) => s.text()).join(' ')).not.toContain('fetch_root')
    streams.send('status', { status: 'finished' })
    await flushPromises()
    expect(wrapper.find('[data-test="update-done"]').exists()).toBe(true)
    // the pair: red -- nothing changed, the reason in words
    const red = await card({
      [`GET ${P}/passport/changes`]: changes({ running }),
      [`GET ${P}/runs/${RUN}`]: verdict('red', [
        {
          phase: 'main',
          stack: 'shop',
          name: 'migrate',
          status: 'failed',
          reason: { code: 'unknown-code-of-a-step' },
          verify: null,
        },
      ]),
    })
    red.streams.send('status', { status: 'finished' })
    await flushPromises()
    expect(red.wrapper.get('[data-test="product-stopped"]').text()).toContain('stopped')
    expect(red.wrapper.get('[data-test="product-nothing-changed"]').text()).toContain('v1.0.7')
    // "Add the setting": the passport's tab, the block of the part stopped
    await red.wrapper.get('[data-test="product-add-setting"]').trigger('click')
    await flushPromises()
    expect(red.router.currentRoute.value.query).toEqual({ tab: 'passport', part: 'shop' })
    expect(red.wrapper.find('[data-test="block-shop"]').exists()).toBe(true)
  })

  it('test_probe_DM_344_nothing_new_said', async () => {
    // An update with nothing new (the machine v0.1.31: steps skipped
    // `nothing-new`) is said in words -- on the card and in the history. The
    // pair: an update that changed the server is said "updated".
    const run = (code: string | null) => ({
      run_id: RUN,
      verb: 'update',
      started_at: '2026-12-21T10:00:00Z',
      ended_at: '2026-12-21T10:01:00Z',
      outcome: null,
      verdict: { result: 'green', verified: true },
      running: false,
      started_by: { kind: 'timer' },
      args: { ref: 'v1.0.7' },
      findings: {
        steps: [
          {
            phase: 'main',
            stack: 'shop',
            name: 'migrate',
            status: code === null ? 'ok' : 'skipped',
            reason: code === null ? null : { code },
            verify: null,
          },
        ],
        doctor_diff: null,
        incomplete: [],
      },
    })
    const nothing = await card({ [`GET ${P}/runs`]: [run('nothing-new')] })
    expect(nothing.wrapper.get('[data-test="product-nothing-new"]').text()).toContain('Nothing new')
    expect(nothing.wrapper.get(`[data-test="run-${RUN}"]`).text()).toContain('Nothing new')
    const done = await card({ [`GET ${P}/runs`]: [run(null)] })
    expect(done.wrapper.find('[data-test="product-nothing-new"]').exists()).toBe(false)
    expect(done.wrapper.get(`[data-test="run-${RUN}"]`).text()).not.toContain('Nothing new')
  })
})
