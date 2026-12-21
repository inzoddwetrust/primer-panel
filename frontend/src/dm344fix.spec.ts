import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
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
import { BUILT_IN } from './texts'
import { stepWord } from './words'
import type { Button } from './server'
import type { Shown } from './passport'

// Probes of FIX DM-344 (the conventions of dm344.spec.ts): the window "Apply
// on the server" opens by its button alone; an apply queued or going is a
// strip with its step in words, never a second Apply; nothing on the page
// says "Later"; the page builds its parts, slots, keys and commands from what
// the server gives -- three sets of data, each drawn whole and nothing else.
// Each probe names its pair and the mutation that turns it red. The names are
// neutral (the owner's rule) and are the fixtures' alone.

const U = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'
const P = `/api/v1/servers/${U}`
const RUN = '2026-12-21T10:00:00Z-ab12'
const SRC = __dirname

// --- a set of data: what one server gives ---------------------------------------
interface World {
  product: string
  // the product's containers, then each service with its own
  containers: string[]
  services: { stack: string; containers: string[] }[]
  slots: string[]
  // the passport's keys of a stack: a parameter and a secret each
  keys: { stack: string; param: string; secret: string }[]
  commands: string[]
}

const NONE: World = {
  product: 'depot',
  containers: ['web'],
  services: [],
  slots: [],
  keys: [{ stack: 'depot', param: 'REGION', secret: 'SIGNER' }],
  commands: [],
}

const TWO: World = {
  product: 'atlas',
  containers: ['web', 'queue'],
  services: [
    { stack: 'ledger', containers: ['api'] },
    { stack: 'courier', containers: ['sender', 'receiver'] },
  ],
  slots: ['skin', 'texts', 'icons'],
  keys: [
    { stack: 'atlas', param: 'CURRENCY', secret: 'SESSIONS' },
    { stack: 'ledger', param: 'ROUNDING', secret: 'VAULT' },
    { stack: 'courier', param: 'SENDER', secret: 'RELAY' },
  ],
  commands: ['recount', 'sweep'],
}

const LONG = [
  'notification-dispatch-gateway',
  'recurring-invoice-reconciler',
  'customer-profile-synchroniser',
  'warehouse-inventory-forecaster',
  'document-rendering-pipeline',
  'realtime-availability-indexer',
  'scheduled-maintenance-coordinator',
]
const SEVEN: World = {
  product: 'harbor',
  containers: ['frontend-application-server', 'background-task-processor'],
  services: LONG.map((stack) => ({ stack, containers: ['long-running-request-handler'] })),
  slots: ['wordmark'],
  keys: LONG.slice(0, 3).map((stack) => ({ stack, param: 'ENDPOINT', secret: 'CREDENTIAL' })),
  commands: ['rebuild-search-index-from-scratch', 'export', 'prune'],
}

const stacksOf = (w: World) => [w.product, ...w.services.map((s) => s.stack)]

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

function button(verb: string, name: Button['name'] = 'never'): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name,
    destructive_options: {},
    sure_below: null,
  }
}

function stack(name: string, containers: string[]) {
  return {
    stack: name,
    release: 'v1.0.7',
    services: [],
    entries: [
      {
        entry: name,
        persistent: false,
        services: containers.map((service) => ({ service, state: 'running', health: 'healthy' })),
      },
    ],
  }
}

function head(w: World) {
  return {
    id: U,
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-21T10:00:00Z',
    machine_version: '0.1.30',
    machine_release: '0.1.30',
    verdict: null,
    stacks: [
      stack(w.product, w.containers),
      ...w.services.map((s) => stack(s.stack, s.containers)),
    ],
    health: null,
    ssl: null,
    measured_at: '2026-12-21T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.30' },
      product: {
        stack: w.product,
        release: 'v1.0.7',
        ref: 'v1.0.7',
        kind: 'tag',
        remote: { tags: [{ tag: 'v1.0.7' }] },
      },
      brand: w.slots.map((slot) => ({
        slot,
        repo: `brand-${slot}`,
        ref: 'main',
        kind: 'branch',
        release: `brand-${slot}@ceaf412abcd1`,
        remote: { tags: [] },
      })),
      services: w.services.map((s) => ({
        stack: s.stack,
        release: '0.9.1',
        locked: '0.9.0',
        tried: true,
        newest: '0.9.1',
      })),
    },
  }
}

function passport(w: World): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['server', 'role'], value: 'test' },
      { path: ['product', 'ref'], value: 'v1.0.7' },
      ...w.keys.map((k) => ({ path: ['params', k.stack, k.param], value: 'x' })),
      ...w.slots.map((slot) => ({ path: ['packages', slot, 'ref'], value: 'main' })),
    ],
    secrets: w.keys.map((k) => ({ stack: k.stack, key: k.secret, state: 'set', value: 'x' })),
    tls: [],
    rules: [],
    problems: [],
    apply: { version: 7, state: 'applied' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: 'k',
  } as Shown
}

function fact(w: World) {
  return {
    ref: 'v1.0.7',
    commit: null,
    domains: [],
    options: [],
    asked: [],
    params: [],
    verbs: w.commands.map((name) => ({
      stack: w.product,
      name,
      args: [],
      roles: null,
      destructive: false,
    })),
  }
}

function changes(extra: Record<string, unknown> = {}) {
  return { version: 7, applied: 7, state: 'applied', changes: [], running: null, ...extra }
}

// saved and not applied, with a real change
const PENDING = changes({
  version: 8,
  state: 'pending',
  changes: [{ component: 'product atlas', now: 'v1.0.7', will: 'v1.0.8' }],
})

interface Streams {
  opened: string[]
  send: (kind: string, data: unknown) => void
}

async function card(
  answers: Record<string, Answer> = {},
  at = `/servers/${U}`,
  w: World = TWO,
  streamed = true,
) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useMeStore().me = me()
  const router = createPanelRouter(createMemoryHistory())
  await router.push(at)
  const api = fakeApi({
    [`GET ${P}`]: head(w),
    [`GET ${P}/runs`]: [],
    [`GET ${P}/commands`]: [],
    [`GET ${P}/verbs`]: [button('update'), button('verb', 'ask'), button('logs-find')],
    [`GET ${P}/passport`]: passport(w),
    [`GET ${P}/passport/changes`]: changes(),
    [`GET ${P}/declared`]: { ref: 'v1.0.7', state: 'read', fact: fact(w), run_id: 'r1' },
    [`POST ${P}/declared`]: { ref: 'v1.0.7', state: 'read', fact: fact(w), run_id: 'r1' },
    [`PUT ${P}/passport/field`]: { version: 8 },
    [`GET ${P}/key-wait`]: null,
    [`GET ${P}/backups`]: { store: true, own: [], others: [] },
    [`GET ${P}/auto-update`]: null,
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
        ...(streamed
          ? {
              [STREAM as symbol]: (url: string) => {
                streams.opened.push(url)
                return {
                  addEventListener: (kind: string, listener: (e: MessageEvent<string>) => void) =>
                    listeners.set(kind, listener),
                  close: () => undefined,
                }
              },
            }
          : {}),
      },
    },
  })
  await flushPromises()
  return { wrapper, asked: api.asked, router, streams }
}

type Page = Awaited<ReturnType<typeof card>>
const has = (p: Page, hook: string) => p.wrapper.find(`[data-test="${hook}"]`).exists()
const applies = (p: Page) =>
  p.asked.filter((a) => a.method === 'POST' && a.path === `${P}/passport/apply`).length
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

// The Panel's answers to an apply: the command made, and `changes` saying it
// runs from then on.
function applying(
  made: () => Response = () => json({ id: 'c1', verb: 'update', state: 'queued' }),
) {
  let sent = false
  return {
    [`POST ${P}/passport/apply`]: () => {
      sent = true
      return made()
    },
    [`GET ${P}/passport/changes`]: () =>
      json(sent ? { ...PENDING, running: { command_id: 'c1', run_id: null } } : PENDING),
  }
}

afterEach(() => {
  vi.useRealTimers()
  window.localStorage.clear()
})

describe('FIX DM-344: the window "Apply on the server"', () => {
  it('test_probe_DM_344_fix_window_never_opens_by_itself', async () => {
    // A passport saved and not applied, with a real change: the strip, the
    // window shut -- at the page opened, at the page opened again (a
    // reload), at `?apply=1`. The pair: the strip's button opens it.
    // Mutation: onMounted opens the window for a pending passport -> red.
    const pending = { [`GET ${P}/passport/changes`]: PENDING }
    const first = await card(pending)
    expect(has(first, 'apply-window')).toBe(false)
    expect(has(first, 'apply-bar')).toBe(true)
    first.wrapper.unmount()
    const again = await card(pending)
    expect(has(again, 'apply-window')).toBe(false)
    const asked = await card(pending, `/servers/${U}?apply=1`)
    expect(has(asked, 'apply-window')).toBe(false)
    expect(has(asked, 'apply-bar')).toBe(true)
    await asked.wrapper.get('[data-test="apply-open"]').trigger('click')
    expect(has(asked, 'apply-window')).toBe(true)
    expect(applies(asked)).toBe(0)
  })

  it('test_probe_DM_344_fix_a_key_saved_opens_no_window', async () => {
    // A key saved on the passport's tab, the passport now ahead of what the
    // server applied: no window, on the tab or back on the Overview; the
    // strip says it. The pair: before the save -- no strip.
    // Mutation: the watcher of a key saved opens the window -> red.
    let saved = false
    const { wrapper, asked, router } = await card(
      {
        [`PUT ${P}/passport/field`]: () => {
          saved = true
          return json({ version: 8 })
        },
        [`GET ${P}/passport/changes`]: () => json(saved ? PENDING : changes()),
      },
      `/servers/${U}?tab=passport`,
    )
    expect(wrapper.find('[data-test="apply-bar"]').exists()).toBe(false)
    await wrapper
      .get('[data-test="field-params.atlas.CURRENCY"] [data-test="edit"]')
      .trigger('click')
    await wrapper.get('[data-test="field-text"]').setValue('eur')
    await wrapper.get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT')).toHaveLength(1)
    expect(wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="apply-bar"]').exists()).toBe(true)
    await router.push(`/servers/${U}`)
    await flushPromises()
    expect(wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="apply-open"]').exists()).toBe(true)
  })

  it('test_probe_DM_344_fix_running_is_a_strip_with_its_step', async () => {
    // An apply queued or taken (`changes.running`): no Apply, the strip; the
    // machine's "step 4 of 5" and the step in words. The pair: only the
    // command known -- "waiting for the server"; nothing running -- the Apply.
    // Mutations: the strip never drawn -> red; `stepsOf` not reading the
    // machine's index and total -> red.
    const running = { command_id: 'c1', run_id: RUN }
    const going = await card({ [`GET ${P}/passport/changes`]: { ...PENDING, running } })
    expect(has(going, 'apply-open')).toBe(false)
    expect(has(going, 'apply-bar')).toBe(false)
    expect(has(going, 'apply-window')).toBe(false)
    expect(going.wrapper.get('[data-test="apply-running"] strong').text()).toBe(
      'Applying on the server',
    )
    going.streams.send('line', {
      seq: 2,
      event: 'step_started',
      phase: 'main',
      stack: 'atlas',
      name: 'migrate',
      order: 4,
      index: 4,
      total: 5,
    })
    await flushPromises()
    const word = stepWord('migrate', 'en')
    expect(word).not.toBe('migrate')
    expect(going.wrapper.get('[data-test="apply-step"]').text()).toBe(`step 4 of 5 · ${word}`)
    const queued = await card({
      [`GET ${P}/passport/changes`]: { ...PENDING, running: { command_id: 'c1', run_id: null } },
    })
    expect(has(queued, 'apply-open')).toBe(false)
    expect(queued.wrapper.get('[data-test="apply-step"]').text()).toBe(BUILT_IN.en?.update.waits)
    expect(BUILT_IN.en?.update.waits).toContain('waiting for the server')
    const still = await card({ [`GET ${P}/passport/changes`]: PENDING })
    expect(has(still, 'apply-running')).toBe(false)
    expect(has(still, 'apply-open')).toBe(true)
  })

  it('test_probe_DM_344_fix_two_presses_one_apply', async () => {
    // "Apply on the server" pressed twice in a row: one POST of the apply.
    // The pair: one press -- one POST.
    // Mutation: `applyPassport` without its guard of a press going -> red.
    const twice = await card(applying())
    await twice.wrapper.get('[data-test="apply-open"]').trigger('click')
    const go = twice.wrapper.get('[data-test="apply-on-server"]')
    void go.trigger('click')
    void go.trigger('click')
    const act = (
      twice.wrapper.vm as unknown as {
        $: { setupState: { applyPassport: () => Promise<unknown> } }
      }
    ).$.setupState.applyPassport
    void act()
    await flushPromises()
    expect(applies(twice)).toBe(1)
    const once = await card(applying())
    await once.wrapper.get('[data-test="apply-open"]').trigger('click')
    await once.wrapper.get('[data-test="apply-on-server"]').trigger('click')
    await flushPromises()
    expect(applies(once)).toBe(1)
  })

  it('test_probe_DM_344_fix_applied_the_page_stays', async () => {
    // After "Apply on the server": the same page -- not the command's screen
    // -- the window shut, the strip of the apply going, no Apply. The pair:
    // before the press the strip is the Apply's.
    // Mutation: `applyPassport` goes to the command's screen -> red.
    const page = await card(applying())
    expect(has(page, 'apply-running')).toBe(false)
    await page.wrapper.get('[data-test="apply-open"]').trigger('click')
    await page.wrapper.get('[data-test="apply-on-server"]').trigger('click')
    await flushPromises()
    expect(page.router.currentRoute.value.name).toBe('server')
    expect(page.router.currentRoute.value.fullPath).toBe(`/servers/${U}`)
    expect(has(page, 'apply-window')).toBe(false)
    expect(has(page, 'apply-running')).toBe(true)
    expect(has(page, 'apply-open')).toBe(false)
  })

  it('test_probe_DM_344_fix_a_second_apply_refused_is_followed', async () => {
    // The Panel refuses a second apply (409) and names the command that goes
    // (`id` beside the error): no error on the page, the window shuts, the
    // page follows that command -- the strip. The pair: a refusal of another
    // kind is an error in the window, which stays.
    // Mutation: the 409 of an apply thrown as any error -> red.
    const refusal = (status: number, beside: Record<string, unknown>) => () =>
      json(
        { error: { class: 'conflict', message: 'An apply is going already' }, ...beside },
        status,
      )
    const page = await card(applying(refusal(409, { id: 'c1', run_url: null })))
    await page.wrapper.get('[data-test="apply-open"]').trigger('click')
    await page.wrapper.get('[data-test="apply-on-server"]').trigger('click')
    await flushPromises()
    expect(applies(page)).toBe(1)
    expect(has(page, 'api-error')).toBe(false)
    expect(has(page, 'apply-window')).toBe(false)
    expect(has(page, 'apply-running')).toBe(true)
    expect(has(page, 'apply-open')).toBe(false)
    const other = await card({
      [`GET ${P}/passport/changes`]: PENDING,
      [`POST ${P}/passport/apply`]: refusal(422, {}),
    })
    await other.wrapper.get('[data-test="apply-open"]').trigger('click')
    await other.wrapper.get('[data-test="apply-on-server"]').trigger('click')
    await flushPromises()
    expect(has(other, 'apply-window')).toBe(true)
    expect(
      other.wrapper.get('[data-test="apply-window"]').find('[data-test="api-error"]').exists(),
    ).toBe(true)
    expect(has(other, 'apply-running')).toBe(false)
  })

  it('test_probe_DM_344_fix_the_panel_restarts_the_strip_stays', async () => {
    // A command taken, the Panel restarting: while the API does not answer
    // the strip stays and no Apply is offered; it answers again -- `running`
    // still there -- the strip; a page opened then (a reload) -- the strip.
    // The pair: the command over -- the Apply's strip is back.
    // Mutation: `loadChanges` forgetting what it knew when the API is silent
    // -> red.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
    let away = false
    let over = false
    const answers = {
      [`GET ${P}/passport/changes`]: () => {
        if (away) throw new TypeError('fetch failed')
        return json(over ? PENDING : { ...PENDING, running: { command_id: 'c1', run_id: null } })
      },
      [`GET ${P}/commands/c1`]: () => {
        if (away) throw new TypeError('fetch failed')
        return json({ id: 'c1', verb: 'update', state: over ? 'done' : 'taken', run_id: null })
      },
    }
    const page = await card(answers, `/servers/${U}`, TWO, false)
    expect(has(page, 'apply-running')).toBe(true)
    away = true
    await vi.advanceTimersByTimeAsync(31_000)
    await flushPromises()
    expect(has(page, 'apply-running')).toBe(true)
    expect(has(page, 'apply-open')).toBe(false)
    away = false
    await vi.advanceTimersByTimeAsync(31_000)
    await flushPromises()
    expect(has(page, 'apply-running')).toBe(true)
    expect(has(page, 'apply-open')).toBe(false)
    const reloaded = await card(answers, `/servers/${U}`, TWO, false)
    expect(has(reloaded, 'apply-running')).toBe(true)
    expect(has(reloaded, 'apply-open')).toBe(false)
    over = true
    await vi.advanceTimersByTimeAsync(31_000)
    await flushPromises()
    expect(has(reloaded, 'apply-running')).toBe(false)
    expect(has(reloaded, 'apply-open')).toBe(true)
  })
})

// --- no "Later" --------------------------------------------------------------------
function files(dir: string, ending: RegExp): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return files(path, ending)
    return ending.test(path) ? [path] : []
  })
}

function values(node: unknown): string[] {
  if (typeof node === 'string') return [node]
  if (node && typeof node === 'object') return Object.values(node).flatMap(values)
  return []
}

function keys(node: unknown): string[] {
  if (!node || typeof node !== 'object') return []
  return Object.entries(node).flatMap(([key, value]) => [key, ...keys(value)])
}

// What a template says or hooks: its comments and its code -- directives,
// `{{ … }}` -- taken out; a button "Later", or a hook named so, is found.
export function laterIn(source: string): string[] {
  const from = source.indexOf('<template')
  const to = source.lastIndexOf('</template>')
  if (from < 0) return []
  const bare = source
    .slice(from, to)
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/\{\{[\s\S]*?\}\}/g, '')
    .replace(/\s(?:v-[\w:.-]+|:[\w.-]+|@[\w.-]+)="[^"]*"/g, ' ')
  return [...bare.matchAll(/\blater\b/gi)].map((m) => m[0])
}

// A text that is the word alone: "Later", "Later…", "Not now".
const PUT_OFF = /^\W*(later|not now|remind me later)\W*$/i

describe('FIX DM-344: nothing is put off', () => {
  it('test_probe_DM_344_fix_no_later_anywhere', () => {
    // No template of the Panel says or hooks "Later", no text of the Panel is
    // that word, no code keeps a version put off. The pair: a key named
    // `later` whose text is a sentence is none of it; the fence finds a
    // button "Later" and a hook `apply-later`.
    // Mutations: a button "Later" in ApplyWindow.vue -> red; a text "Later"
    // in texts/en.json -> red.
    const found = files(SRC, /\.vue$/).flatMap((path) =>
      laterIn(readFileSync(path, 'utf-8')).map((hit) => `${relative(SRC, path)}: ${hit}`),
    )
    expect(found).toEqual([])
    expect(values(BUILT_IN.en).filter((text) => PUT_OFF.test(text))).toEqual([])
    const code = files(SRC, /\.(ts|vue)$/).filter((path) => !/\.spec\.ts$/.test(path))
    const kept = code.filter((path) =>
      /laterKey|apply-later|apply\.later/.test(readFileSync(path, 'utf-8')),
    )
    expect(kept.map((path) => relative(SRC, path))).toEqual([])
    // the pair
    expect(keys(BUILT_IN.en)).toContain('later')
    expect(PUT_OFF.test('Available once the product stands, later.')).toBe(false)
    expect(PUT_OFF.test('Later…')).toBe(true)
    expect(laterIn('<template><button>Later</button></template>')).toEqual(['Later'])
    expect(laterIn('<template><b data-test="apply-later">x</b></template>')).toEqual(['later'])
    expect(laterIn('<template><!-- later --><p>{{ t("a.later") }}</p></template>')).toEqual([])
  })

  it('test_probe_DM_344_fix_the_window_has_one_way_on', async () => {
    // The window "Apply on the server": its one button applies, its cross
    // shuts it -- nothing in it puts the apply off. The pair: shut by the
    // cross, nothing is sent and the strip's Apply opens it again.
    // Mutation: a second button in the window's foot -> red.
    const page = await card({ [`GET ${P}/passport/changes`]: PENDING })
    await page.wrapper.get('[data-test="apply-open"]').trigger('click')
    const foot = page.wrapper.get('[data-test="apply-window"] .mf')
    expect(foot.findAll('button').map((b) => b.attributes('data-test'))).toEqual([
      'apply-on-server',
    ])
    expect(page.wrapper.get('[data-test="apply-window"]').text()).not.toMatch(/\blater\b/i)
    await page.wrapper.get('[data-test="window-close"]').trigger('click')
    expect(has(page, 'apply-window')).toBe(false)
    expect(applies(page)).toBe(0)
    expect(window.localStorage.length).toBe(0)
    await page.wrapper.get('[data-test="apply-open"]').trigger('click')
    expect(has(page, 'apply-window')).toBe(true)
  })
})

// --- the page is built from the data -----------------------------------------------
const SETS: [string, World][] = [
  ['no service', NONE],
  ['two services and three slots', TWO],
  ['seven services with long names', SEVEN],
]
const hooks = (p: Page, within: string, prefix: string) =>
  p.wrapper
    .findAll(`${within} [data-test^="${prefix}"]`)
    .map((found) => found.attributes('data-test') ?? '')

describe('FIX DM-344: the page is built from what the server gives', () => {
  it.each(SETS)('test_probe_DM_344_fix_overview_from_data: %s', async (_name, w) => {
    // The Overview of a set: a tile a service, a fold a stack (then the
    // machine, then the packages where there is a slot), a row a container,
    // a row a slot, an option a command, a place of the search a stack --
    // those and no other. The pair: the other two sets, drawn by the same
    // code, differ in every list.
    // Mutations (each -> red): the tiles of two parts at most; a fold
    // dropped; the rows of one container a stack; a slot dropped; the
    // commands of two at most; the search without the last stack.
    const page = await card({}, `/servers/${U}`, w)
    const services = w.services.map((s) => s.stack)
    // tiles: the parts, each by its stack; the packages by their slots
    const tiles = hooks(page, '[data-test="tiles"]', 'tile-').filter(
      (hook) => !/^tile-(follows|slot|update)-|^tile-packages$/.test(hook),
    )
    expect(tiles).toEqual(services.map((s) => `tile-${s}`))
    expect(hooks(page, '[data-test="tiles"]', 'tile-slot-')).toEqual(
      w.slots.map((slot) => `tile-slot-${slot}`),
    )
    expect(has(page, 'tile-packages')).toBe(w.slots.length > 0)
    // folds of "Inside the box"
    expect(
      page.wrapper.findAll('[data-test="installed"] details').map((d) => d.attributes('data-test')),
    ).toEqual([
      ...stacksOf(w).map((s) => `comp-${s}`),
      'comp-server',
      ...(w.slots.length ? ['comp-packages'] : []),
    ])
    // rows: a container each, `<entry> <service>`
    const all = [{ stack: w.product, containers: w.containers }, ...w.services]
    for (const s of all) {
      expect(hooks(page, `[data-test="body-${s.stack}"]`, 'row-'), s.stack).toEqual(
        s.containers.map((c) => `row-${s.stack} ${c}`),
      )
    }
    if (w.slots.length) {
      expect(hooks(page, '[data-test="body-packages"]', 'row-')).toEqual(
        w.slots.map((slot) => `row-${slot}`),
      )
    }
    // the product's commands
    expect(hooks(page, '[data-test="group-commands"]', 'button-verb-')).toEqual(
      w.commands.map((name) => `button-verb-${w.product}-${name}`),
    )
    expect(has(page, 'command-select')).toBe(w.commands.length > 0)
    // where the search looks
    expect(page.wrapper.findAll('[data-test="log-where"] option').map((o) => o.text())).toEqual([
      'Everywhere',
      ...stacksOf(w),
    ])
  })

  const blocksOf = (p: Page) =>
    p.wrapper
      .findAll('[data-test="passport-tab"] details[data-test^="block-"]')
      .map((d) => d.attributes('data-test') ?? '')
  const once = (list: string[]) => [...new Set(list)]

  it.each(SETS)('test_probe_DM_344_fix_passport_from_data: %s', async (_name, w) => {
    // The passport's tab of a set: a block the server, a block a stack, the
    // packages where the passport names a slot; in a stack's block its
    // parameter and its secret, by the passport's path -- those and no other.
    // (That each stands once is the probe below.)
    // Mutation: the tab without the block of the last stack -> red.
    const page = await card({}, `/servers/${U}?tab=passport`, w)
    await flushPromises()
    expect(once(blocksOf(page))).toEqual([
      'block-server',
      ...stacksOf(w).map((s) => `block-${s}`),
      ...(w.slots.length ? ['block-brand'] : []),
    ])
    for (const s of stacksOf(w)) {
      const mine = w.keys.filter((k) => k.stack === s)
      const block = `[data-test="block-${s}"]`
      expect(once(hooks(page, block, 'field-params.')), s).toEqual(
        mine.map((k) => `field-params.${s}.${k.param}`),
      )
      expect(once(hooks(page, block, `secret-${s}.`)), s).toEqual(
        mine.map((k) => `secret-${s}.${k.secret}`),
      )
    }
  })

  // FIX DM-344, a fault found by the probes: a stack the server names both
  // among its components and among its stacks gets its block of the
  // passport's tab twice (`installedStacks` of views/ServerView.vue lists it
  // twice). Recorded as failing until the list is of each stack once.
  it.each(SETS)('each block of the passport stands once: %s', async (_name, w) => {
    const page = await card({}, `/servers/${U}?tab=passport`, w)
    await flushPromises()
    expect(blocksOf(page)).toEqual(once(blocksOf(page)))
  })

  it.each(SETS)('test_probe_DM_344_fix_names_letter_for_letter: %s', async (_name, w) => {
    // Every name of a set -- stack, container, slot, key, command -- stands
    // on the page letter for letter, and the Panel's texts hold none of them:
    // no key and no text of texts/en.json is a name of a fixture. The pair:
    // a name of another set is nowhere on this page.
    // Mutations: the fold's title capitalised -> red; a key of en.json named
    // as a fixture's stack -> red.
    const overview = (await card({}, `/servers/${U}`, w)).wrapper
    const tab = await card({}, `/servers/${U}?tab=passport`, w)
    await flushPromises()
    for (const s of stacksOf(w)) {
      expect(overview.get(`[data-test="fold-${s}"] .ti`).text()).toBe(s)
      expect(tab.wrapper.get(`[data-test="block-${s}"] summary`).text()).toContain(s)
    }
    for (const s of w.services) {
      expect(overview.get(`[data-test="tile-${s.stack}"]`).text()).toContain(s.stack)
    }
    for (const s of [{ stack: w.product, containers: w.containers }, ...w.services]) {
      for (const c of s.containers) {
        expect(overview.get(`[data-test="row-${s.stack} ${c}"]`).text()).toContain(c)
      }
    }
    for (const slot of w.slots) {
      expect(overview.get(`[data-test="tile-slot-${slot}"]`).text()).toContain(slot)
      expect(overview.get(`[data-test="row-${slot}"]`).text()).toContain(slot)
    }
    for (const name of w.commands) {
      expect(overview.get(`[data-test="button-verb-${w.product}-${name}"]`).text()).toContain(name)
    }
    for (const k of w.keys) {
      expect(tab.wrapper.get(`[data-test="field-params.${k.stack}.${k.param}"]`).text()).toContain(
        k.param,
      )
      expect(tab.wrapper.get(`[data-test="secret-${k.stack}.${k.secret}"]`).text()).toContain(
        k.secret,
      )
    }
    const names = [
      ...stacksOf(w),
      ...w.containers,
      ...w.services.flatMap((s) => s.containers),
      ...w.slots.filter((slot) => slot !== 'texts'), // `texts` is a word of English too
      ...w.keys.flatMap((k) => [k.param, k.secret]),
      ...w.commands,
    ].map((name) => name.toLowerCase())
    const own = [...keys(BUILT_IN.en), ...values(BUILT_IN.en)].map((text) => text.toLowerCase())
    expect(names.filter((name) => own.includes(name))).toEqual([])
    // the pair: the names of the other sets are not on this page
    const others = SETS.map(([, other]) => other)
      .filter((other) => other !== w)
      .flatMap((other) => stacksOf(other))
    const said = overview.text() + tab.wrapper.text()
    expect(others.filter((name) => said.includes(name))).toEqual([])
  })
})
