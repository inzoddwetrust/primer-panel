import { BUILT_IN } from '../texts'
import { describe, expect, it } from 'vitest'
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import ServerView from './ServerView.vue'
import { page } from '../testing'
import type { RunRow } from '../server'
import type { Button } from '../server'

// A server's card (DM-155). Changed by DM-229: the actions are tasks, each
// through its window -- the tests of the old form (a field, the name typed,
// "are you sure?") are gone with it; the probe of DM-155 keeps its claim,
// "each button queues its own verb", on the new hooks (the dispatcher's word).

const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
}

const HASH = '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708'
const FAR = '2027-02-17T00:00:00Z'

function head(role: string) {
  return {
    id: 's1',
    name: 'alpha-test',
    role,
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: null,
    machine_version: null as string | null,
    machine_release: '0.1.9',
    verdict: null,
    stacks: null as unknown,
    health: null,
    ssl: null as unknown,
    measured_at: null,
    reasons: [] as string[],
  }
}

// A server with its product and a service on it, measured.
function standing(role: string) {
  return {
    ...head(role),
    machine_version: '0.1.12',
    ssl: { mode: 'letsencrypt', expires: FAR, renews_from: '2027-01-18T00:00:00Z' },
    stacks: [
      {
        stack: 'shop',
        release: HASH,
        services: [],
        entries: [
          {
            entry: 'shop',
            persistent: false,
            services: [
              { service: 'app', state: 'running', health: 'healthy' },
              { service: 'worker', state: 'exited', health: 'none' },
            ],
          },
        ],
      },
      {
        stack: 'store',
        release: 'v4.2.0',
        services: [],
        entries: [
          {
            entry: 'store',
            persistent: true,
            services: [{ service: 's3', state: 'running', health: 'healthy' }],
          },
        ],
      },
    ],
  }
}

// DM-238: the same server as a machine with components says it -- the
// machine and its parts, a brand, the product, a service; the product's
// entry has a database and a one-off job, the service's none.
const HEAD = '0123456789abcdef0123456789abcdef01234567'
function components(role: string) {
  const old = standing(role)
  const [shop, store] = old.stacks
  return {
    ...old,
    stacks: [
      {
        ...shop,
        entries: [
          {
            ...shop!.entries[0]!,
            database: true,
            jobs: [
              {
                job: 'migrate',
                service: 'migrate',
                last: { result: 'ok', at: '2026-11-28T10:00:00Z' },
              },
            ],
          },
        ],
      },
      { ...store, entries: [{ ...store!.entries[0]!, database: false }] },
    ],
    components: {
      machine: { version: '0.1.12' },
      product: {
        stack: 'shop',
        release: HASH,
        ref: 'dev',
        kind: 'branch',
        instance: 'beta',
        instance_set: { at: '2026-11-28T09:00:00Z', run_id: 'r-not-in-history', via: 'timer' },
        remote: {
          head: { commit: HEAD, committed_at: '2026-11-29T10:00:00Z' },
          tags: [
            { tag: 'v1.2.0', commit: HEAD, tagged_at: '2026-11-29T10:00:00Z' },
            { tag: 'v1.1.0', commit: HASH, tagged_at: '2026-11-20T10:00:00Z' },
          ],
        },
      },
      brand: [
        {
          slot: 'skin',
          repo: 'git@x:o/brand.git',
          ref: 'main',
          kind: 'branch',
          release: 'fedcba987654',
          remote: { head: { commit: HEAD, committed_at: '2026-11-29T10:00:00Z' }, tags: [] },
        },
      ],
      // changed by DM-344 (п.4): a newer version out -- the tile's Update
      services: [
        { stack: 'store', release: 'v4.2.0', locked: 'v4.2.0', tried: false, newest: '4.2.1' },
      ],
    },
    machine_parts: [
      { part: 'agent', state: 'active' },
      { part: 'edge', state: 'running' },
      { part: 'egress', state: 'running' },
      { part: 'timer:gc', state: 'active', next_at: '2026-11-30T02:00:00Z' },
    ],
  }
}

const NONE = { type: 'object', properties: {} }
function button(verb: string, extra: Partial<Button> = {}): Button {
  return {
    verb,
    preset: {},
    schema: NONE,
    positionals: [],
    sure: false,
    name: 'never',
    destructive_options: {},
    sure_below: null,
    ...extra,
  }
}
// Every button the API can give a person with every right, written out.
const ALL: Button[] = [
  button('status'),
  button('self-update', {
    schema: {
      type: 'object',
      properties: { tag: { type: 'string', enum: ['v0.1.12', 'v0.1.13'] } },
    },
  }),
  button('doctor'),
  button('start'),
  button('stop'),
  button('restart'),
  button('install'),
  button('update'),
  button('deploy'),
  button('rollback'),
  button('reinstall', { name: 'always' }),
  button('destroy', { name: 'always' }),
  button('db', { name: 'when', destructive_options: { action: ['restore', 'reset'] } }),
  button('backup'),
  button('restore', { name: 'when' }),
  button('seed', { name: 'when' }),
  button('gc'),
  button('ssl', { preset: { action: 'renew' } }),
  button('verb', { name: 'ask' }),
]

const COPY = {
  entry: 'shop',
  path: '/opt/pridem/backups/2026-11-28T23:10:00Z-ab12/shop.dump',
  bytes: 2097152,
  kind: 'backup',
  at: '2026-11-28T23:10:00Z',
  run_id: '2026-11-28T23:10:00Z-ab12',
}
const RELEASES = {
  root: 'shop',
  current: { release: 'v1.1.0', at: '2026-11-20T10:00:00Z', run_id: '2026-11-20T10:00:00Z-aa01' },
  previous: { release: 'v1.0.0', at: '2026-11-10T10:00:00Z', run_id: '2026-11-10T10:00:00Z-aa02' },
  deployed: ['v1.2.0', 'v1.1.0'],
}
const COMMAND = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'

// DM-228: a backup of this server and one of another of the project
const BACKUPS = {
  store: true,
  own: [
    {
      id: 'b1',
      made_at: '2026-12-08T03:00:00Z',
      bytes: 50331648,
      databases: 1,
      volumes: 1,
      server: 'alpha-test',
      place: 'a/alpha-test/2026-12-08T03-00-00Z',
    },
  ],
  others: [
    {
      id: 'b2',
      made_at: '2026-12-07T03:00:00Z',
      bytes: 1048576,
      databases: 1,
      volumes: 0,
      server: 'alpha-prod',
      place: 'a/alpha-prod/2026-12-07T03-00-00Z',
    },
  ],
}

// DM-310: a passport of the base (version 4, product.ref "dev"), applied
const SHOWN = {
  state: 'ready',
  base: 4,
  version: 4,
  fields: [{ path: ['product', 'ref'], value: 'dev' }],
  secrets: [],
  tls: [],
  rules: [],
  problems: [],
  apply: { version: 4, state: 'applied' },
  copy: { version: 4, behind: false, error: null, next_at: null },
  store: 'primer-ops',
  panel_key: 'k',
}
const APPLIED = { version: 4, applied: 4, state: 'applied', changes: [] }

function answers(server: unknown, extra: Record<string, unknown> = {}) {
  return {
    'GET /api/v1/servers/s1': server,
    'GET /api/v1/servers/s1/runs': [],
    'GET /api/v1/servers/s1/commands': [],
    'GET /api/v1/servers/s1/verbs': ALL,
    'GET /api/v1/servers/s1/releases': RELEASES,
    'GET /api/v1/servers/s1/copies': [COPY],
    'GET /api/v1/servers/s1/key-wait': null,
    // DM-228: the server's backups
    'GET /api/v1/servers/s1/backups': BACKUPS,
    'POST /api/v1/servers/s1/commands': { id: COMMAND, state: 'queued', run_id: null },
    // DM-310: the passport, what applying it changes, its edit and its apply
    'GET /api/v1/servers/s1/passport': SHOWN,
    'GET /api/v1/servers/s1/passport/changes': APPLIED,
    'PUT /api/v1/servers/s1/passport/field': { version: 5 },
    'POST /api/v1/servers/s1/passport/apply': { id: COMMAND, state: 'queued', run_id: null },
    ...extra,
  }
}

async function card(server: unknown = standing('test'), extra: Record<string, unknown> = {}) {
  return page(ServerView, { serverId: 's1' }, ME, answers(server, extra))
}

// Press a button, tick what is dangerous, confirm; what was posted.
// Changed by DM-310: a component's update through the passport -- its window,
// if it has one, then "Apply on the server".
// changed by FIX DM-344: the packages' update is their tile's button
const HOOK: Record<string, string> = { 'update-brand': 'tile-update-packages' }
const hookOf = (id: string) => HOOK[id] ?? `button-${id}`

async function press(wrapper: VueWrapper, id: string, typed?: string): Promise<void> {
  await wrapper.get(`[data-test="${hookOf(id)}"]`).trigger('click')
  await flushPromises()
  // changed by DM-344 (п.4): the update of the product or of a part -- its
  // window, the newest chosen, its button
  const update = wrapper.find('[data-test="update-go"]')
  if (update.exists()) {
    // Changed by DM-235, by the dispatcher's word: the window opens on what
    // runs or on the branch, a release is chosen by hand -- the product's
    // update has its row of the newest release, always; a part's, if any
    const release = wrapper.find('[data-test="version-newest"] input')
    if (id === 'update-shop') expect(release.exists(), id).toBe(true)
    if (release.exists()) await release.setValue(true)
    await update.trigger('click')
    await flushPromises()
    return
  }
  // DM-326: a version typed in its window (a service's)
  if (typed !== undefined) await wrapper.get('[data-test="dialog-field"]').setValue(typed)
  const tick = wrapper.find('[data-test="understand"] input')
  if (tick.exists()) await tick.setValue(true)
  const confirm = wrapper.find('[data-test="dialog-confirm"]')
  if (confirm.exists()) await confirm.trigger('click')
  await flushPromises()
  const apply = wrapper.find('[data-test="apply-on-server"]')
  if (apply.exists()) await apply.trigger('click')
  await flushPromises()
}

function ids(wrapper: VueWrapper, group: string): string[] {
  return wrapper
    .get(`[data-test="group-${group}"]`)
    .findAll('button')
    .map((b) => String(b.attributes('data-test')).replace(/^button-/, ''))
}

describe('a server’s card', () => {
  // DM-235, delivery 2a, item 6: the tile's "… is out" on a server that runs
  // a commit -- by the dates of the commits, the window's data; no dates --
  // no release called out; on a tag -- as before, by the versions
  it('test_probe_DM_235_the_tile_says_out_by_the_commits_dates', async () => {
    const dated = (committed: string) => ({
      tags: ['v1.2.0', 'v1.1.0'],
      live: true,
      said: null,
      dated: { 'v1.2.0': { tagged_at: '2026-12-26T10:00:00Z', committed_at: committed } },
      running: '2026-12-20T10:00:00Z',
      head: null,
    })
    const out = async (tags: unknown, server: unknown = components('test')) => {
      const extra = tags === undefined ? {} : { 'GET /api/v1/servers/s1/tags': tags }
      const { wrapper } = await card(server, extra)
      const said = wrapper.find('[data-test="product-newer"]')
      return said.exists() ? said.text() : null
    }
    // a commit: its code newer -- out; older -- not; no dates -- not
    expect(await out(dated('2026-12-22T10:00:00Z'))).toBe('v1.2.0 is out')
    expect(await out(dated('2026-12-18T10:00:00Z'))).toBeNull()
    expect(await out({ tags: ['v1.2.0'], live: true, said: null })).toBeNull()
    expect(await out(undefined)).toBeNull()
    // and with no dates not "up to date" either: only when it was installed
    const { wrapper } = await card(components('test'))
    expect(wrapper.find('[data-test="product-up-to-date"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="product-installed"]').exists()).toBe(true)
    // a tag: by the versions, as before (the mirror's v1.2.0 above v1.1.0)
    const onTag = components('test')
    const tagged = {
      ...onTag,
      components: {
        ...onTag.components,
        product: { ...onTag.components.product, release: 'v1.1.0', ref: 'v1.1.0', kind: 'tag' },
      },
    }
    expect(await out(undefined, tagged)).toBe('v1.2.0 is out')
  })

  // DM-235, delivery 2, row 7: the Panel's GitHub app not on the repository --
  // said which repository and whose account installs it, with its link; the
  // versions below are the box's mirror's, as before the app
  it('test_probe_DM_235_no_app_offers_the_server_s_versions', async () => {
    const install = {
      repo: 'o/shop',
      account: 'o',
      url: 'https://github.com/apps/made-up/installations/new',
    }
    const { wrapper } = await card(components('test'), {
      'GET /api/v1/servers/s1/tags': { tags: [], live: false, said: 'app-absent', install },
    })
    await wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="update-install"]').text()).toContain('o/shop')
    expect(wrapper.get('[data-test="update-install"] a').attributes('href')).toBe(install.url)
    expect(wrapper.get('[data-test="version-newest"] b').text()).toBe('v1.2.0')
  })

  it('test_probe_DM_155_each_button_queues_its_own_verb', async () => {
    // Changed by DM-229, by the dispatcher's word: the hooks of the old form
    // (`command`, `queue`, a field per argument) are gone with it; every
    // button of the card -- now through its window -- still queues its own
    // verb with its own arguments, written out.
    // Changed by DM-238, by the dispatcher's word: the updates left the
    // actions for the components' own buttons -- written out the same way;
    // the claim is the same.
    // Changed by DM-252, by the dispatcher's word: on test the product's
    // update puts the version typed (the passport's ref at first) by deploy,
    // and a test box rolls back too (the machine's DM-248); the claim is the
    // same.
    // Changed by DM-310, by the dispatcher's word (Р3, 14.12): the brand's and
    // the product's updates go through the passport and `update` -- the
    // product's version into product.ref when it differs, then one window
    // "Apply on the server", its POST .../passport/apply; written out the same
    // way, the claim is the same.
    // Changed by DM-323, by the dispatcher's word (Р5, 16.12): the brand's
    // button applies the brand alone -- `update brand`, its own command; the
    // claim is the same.
    // Changed by DM-326, by the dispatcher's word (the work of 20.12, p.3): a
    // service's update on test puts the version typed into the passport
    // (`services.<stack>.version`, the machine v0.1.29), then the window
    // "Apply on the server"; written out the same way, the claim is the same.
    // Changed by DM-344, by the dispatcher's word (п.4, Р3, Р4): the
    // product's and a part's Update -- one window, the newest chosen; pressed,
    // the version into the passport when it differs and one POST
    // .../passport/apply; the window reads what the version declares
    // (`declared`, a reading, no command) -- written out the same way, the
    // claim is the same.
    // Changed by FIX DM-344, by the handoff: the look is the mock-up's -- the
    // packages' update is the button of their tile, the machine's a tile of
    // "Do something"; every button still queues its own verb with its own
    // arguments, written out the same way.
    // Changed by DM-235, by the dispatcher's word: the window opens on what
    // runs or on the branch, a release is chosen by hand (`press`) -- the
    // product's row of its newest release is there, the claim is the same.
    type Sent = { verb: string; args: Record<string, unknown> } | { put?: unknown; apply: true }
    const expected: Record<string, Record<string, Sent>> = {
      test: {
        seed: { verb: 'seed', args: { list_: true } },
        doctor: { verb: 'doctor', args: {} },
        gc: { verb: 'gc', args: {} },
        backup: { verb: 'backup', args: {} },
        'db-dump': { verb: 'db', args: { action: 'dump', stack: 'shop' } },
        'db-restore': {
          verb: 'db',
          args: { action: 'restore', stack: 'shop', dump: COPY.path, confirm: 'alpha-test' },
        },
        reinstall: { verb: 'reinstall', args: { confirm: 'alpha-test' } },
        destroy: { verb: 'destroy', args: { confirm: 'alpha-test' } },
        'update-machine': { verb: 'self-update', args: { tag: 'v0.1.13' } },
        'update-brand': { verb: 'update', args: { component: 'brand' } },
        'update-shop': {
          put: { base: 4, path: ['product', 'ref'], value: 'v1.2.0' },
          apply: true,
        },
        rollback: { verb: 'rollback', args: {} },
        // changed by DM-375 (Р3): the whole `services.<stack>` -- a service
        // is exactly one of version and commit, a commit it stood on goes
        'update-store': {
          put: { base: 4, path: ['services', 'store'], value: { version: '4.2.1' } },
          apply: true,
        },
        'restart-shop-app': { verb: 'restart', args: { stack: 'shop', service: 'app' } },
        'stop-shop-app': { verb: 'stop', args: { stack: 'shop', service: 'app' } },
        'start-shop-worker': { verb: 'start', args: { stack: 'shop', service: 'worker' } },
        'restart-store': { verb: 'restart', args: { stack: 'store' } },
        'stop-store': { verb: 'stop', args: { stack: 'store' } },
        'restart-store-s3': { verb: 'restart', args: { stack: 'store', service: 's3' } },
        'stop-store-s3': { verb: 'stop', args: { stack: 'store', service: 's3' } },
      },
      prod: {
        'update-shop': {
          put: { base: 4, path: ['product', 'ref'], value: 'v1.2.0' },
          apply: true,
        },
        'update-brand': { verb: 'update', args: { component: 'brand' } },
        rollback: { verb: 'rollback', args: {} },
      },
    }
    for (const [role, buttons] of Object.entries(expected)) {
      const { wrapper } = await card(components(role))
      const shown = wrapper.findAll('button[data-test]').map((b) => b.attributes('data-test'))
      for (const [id, body] of Object.entries(buttons)) {
        expect(shown).toContain(hookOf(id))
        const { wrapper: fresh, asked } = await card(components(role))
        await press(fresh, id, id === 'update-store' ? '4.2.1' : undefined)
        const posts = asked
          .filter((a) => a.method === 'POST' && a.path !== '/api/v1/servers/s1/declared')
          .map((a) => [a.path, a.body])
        const puts = asked.filter((a) => a.method === 'PUT').map((a) => a.body)
        if ('apply' in body) {
          expect(posts, id).toEqual([['/api/v1/servers/s1/passport/apply', { confirmed: true }]])
          expect(puts, id).toEqual(body.put === undefined ? [] : [body.put])
        } else {
          expect(posts, id).toEqual([['/api/v1/servers/s1/commands', { ...body, confirmed: true }]])
          expect(puts, id).toEqual([])
        }
      }
    }
  })

  // FIX DM-344, found by the probe above: the product's own "Restart" and
  // "Stop" (its one entry as a whole -- `restart-shop`, `stop-shop`) are on
  // the page nowhere: InsideBox leaves them to "Do something", which does
  // not hold them. Red until the page gives them a place; then `it.fails`
  // goes and the two return to the table of the probe above.
  it('the product’s restart and stop of its whole entry are on the page', async () => {
    const { wrapper } = await card(components('test'))
    expect(wrapper.find('[data-test="button-restart-shop"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="button-stop-shop"]').exists()).toBe(true)
  })

  it('test_probe_DM_310_one_apply_on_the_server_page', async () => {
    // DM-310 (the owner's word 14.12): a passport saved and not applied --
    // one "Apply on the server", what it changes a component a line. No tick
    // on prod.
    // Changed by FIX DM-344: the window never opens by itself -- the strip
    // "N changes not applied" has the one Apply; the window has one button
    // and its cross; applied, the page stays and shows the apply going.
    const PENDING = {
      version: 5,
      applied: 4,
      state: 'pending',
      changes: [
        { component: 'product', now: 'dev', will: 'v1.2.0' },
        { component: 'brand skin', now: 'main @ fedcba987654', will: 'main @ 0123456789ab' },
      ],
    }
    for (const role of ['test', 'prod']) {
      const { wrapper, asked, router } = await card(components(role), {
        'GET /api/v1/servers/s1/passport/changes': PENDING,
      })
      expect(wrapper.find('[data-test="apply-window"]').exists(), role).toBe(false)
      const bar = wrapper.get('[data-test="apply-bar"]')
      // changed by DM-344 (Р2): "N changes not applied" -- 5 less 4
      expect(bar.text()).toContain('1 change not applied')
      await bar.get('[data-test="apply-open"]').trigger('click')
      const window = wrapper.get('[data-test="apply-window"]')
      expect(window.get('[data-test="change-product"]').text()).toContain('dev → v1.2.0')
      expect(window.find('[data-test="understand"]').exists(), role).toBe(false)
      // one button, and the cross
      expect(window.findAll('.mf button').map((b) => b.attributes('data-test'))).toEqual([
        'apply-on-server',
      ])
      await window.get('[data-test="window-close"]').trigger('click')
      expect(wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
      await wrapper.get('[data-test="apply-open"]').trigger('click')
      await wrapper.get('[data-test="apply-on-server"]').trigger('click')
      await flushPromises()
      const posts = asked.filter((a) => a.method === 'POST').map((a) => [a.path, a.body])
      expect(posts, role).toEqual([['/api/v1/servers/s1/passport/apply', { confirmed: true }]])
      expect(router.currentRoute.value.name).not.toBe('command')
      expect(wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
      expect(wrapper.find('[data-test="apply-running"]').exists()).toBe(true)
      expect(wrapper.find('[data-test="apply-open"]').exists()).toBe(false)
    }
    // the pair: a passport applied -- no window, no bar
    const applied = await card(components('test'))
    expect(applied.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    expect(applied.wrapper.find('[data-test="apply-bar"]').exists()).toBe(false)
    // the old address of "Apply on the server →" opens nothing by itself
    const sent = await page(
      ServerView,
      { serverId: 's1' },
      ME,
      answers(components('test')),
      '/servers/s1?apply=1',
    )
    expect(sent.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
  })

  it('shows the server’s address with "Copy" (DM-310)', async () => {
    const { wrapper } = await card({ ...standing('test'), ip: '38.180.114.142' })
    // changed by FIX DM-344: the address is the button that copies it
    expect(wrapper.get('[data-test="copy-ip"] [data-test="copy-value"]').text()).toBe(
      '38.180.114.142',
    )
    expect(wrapper.find('[data-test="ip-value"]').exists()).toBe(false)
    const none = await card(standing('test'))
    expect(none.wrapper.get('[data-test="ip-value"]').text()).toBe(BUILT_IN.en?.fleet.no_data)
    expect(none.wrapper.find('[data-test="copy-ip"]').exists()).toBe(false)
  })

  it('leads to the command’s screen at once', async () => {
    const { wrapper, router } = await card()
    await press(wrapper, 'doctor')
    expect(router.currentRoute.value.name).toBe('command')
    expect(router.currentRoute.value.params).toEqual({ serverId: 's1', commandId: COMMAND })
  })

  it('a dangerous action waits for the tick, and says what the chosen copy loses', async () => {
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-db-restore"]').trigger('click')
    const confirm = wrapper.get('[data-test="dialog-confirm"]')
    expect((confirm.element as HTMLButtonElement).disabled).toBe(true)
    await confirm.trigger('click')
    await flushPromises()
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
    expect(wrapper.get('[data-test="dialog-loss"]').text()).toContain('shop')
    expect(wrapper.get(`[data-test="choice-${COPY.path}"]`).text()).toContain('backup')
    await wrapper.get('[data-test="understand"] input').setValue(true)
    expect((confirm.element as HTMLButtonElement).disabled).toBe(false)
    // the pair: a window that is not dangerous has no tick
    await wrapper.get('[data-test="dialog-cancel"]').trigger('click')
    await wrapper.get('[data-test="button-doctor"]').trigger('click')
    expect(wrapper.find('[data-test="understand"]').exists()).toBe(false)
  })

  it('has the buttons of its role; an update is at each component, none in the actions', async () => {
    // changed by DM-238: no update, deploy or machine update in the actions
    const test = await card(components('test'))
    // changed by DM-252 (the machine's DM-248): a test box rolls back anywhere
    // changed by DM-344 (the mock-up): "Roll back" is the product card's
    // changed by FIX DM-344: the restart and stop of the product's one entry
    // are among its actions (the mock-up's group of the product)
    expect(ids(test.wrapper, 'product')).toEqual(['restart-shop', 'stop-shop', 'seed'])
    expect(
      test.wrapper.find('[data-test="product-card"] [data-test="button-rollback"]').exists(),
    ).toBe(true)
    // changed by FIX DM-344 (the mock-up): the machine's update and "Copy for
    // AI" are tiles of the server's group
    // changed by the owner's word 22.12: the machine's update is in the
    // machine's line of "Inside", "Copy for AI" in the corner of the page
    expect(ids(test.wrapper, 'server')).toEqual(['doctor', 'gc'])
    expect(
      test.wrapper.find('[data-test="fold-server"] [data-test="button-update-machine"]').exists(),
    ).toBe(true)
    expect(test.wrapper.find('.sv-head [data-test="copy-ai"]').exists()).toBe(true)
    expect(test.wrapper.find('[data-test="do-something"] [data-test="copy-ai"]').exists()).toBe(
      false,
    )
    const prod = await card(components('prod'))
    // changed by FIX DM-344: on prod the group holds the restart and stop of
    // the product's entry alone -- no sample data
    expect(ids(prod.wrapper, 'product')).toEqual(['restart-shop', 'stop-shop'])
    expect(
      prod.wrapper.get('[data-test="product-card"] [data-test="button-rollback"]').text(),
    ).toBe('Roll back')
    // a service on prod has no update: the product's release gives its version
    expect(test.wrapper.find('[data-test="button-update-store"]').exists()).toBe(true)
    expect(prod.wrapper.find('[data-test="button-update-store"]').exists()).toBe(false)
    expect(prod.wrapper.find('[data-test="button-update-shop"]').exists()).toBe(true)
    // no "check the state", no "more" (changed by FIX DM-344: the search in
    // the logs and the product's commands are forms of their cards)
    for (const wrapper of [test.wrapper, prod.wrapper]) {
      expect(wrapper.find('[data-test="button-status"]').exists()).toBe(false)
      expect(wrapper.find('details.more').exists()).toBe(false)
    }
  })

  it('offers "Install" alone on a server with nothing on it', async () => {
    const { wrapper } = await card({ ...standing('test'), stacks: [] })
    expect(ids(wrapper, 'product')).toEqual(['install'])
    expect(wrapper.find('[data-test="group-data"]').exists()).toBe(false)
    // changed by FIX DM-344 (the mock-up): the removal of the server is among
    // the dangerous -- alone there with nothing installed (changed by DM-406:
    // with "Reinstall the server" beside it)
    expect(ids(wrapper, 'danger')).toEqual(['remove-server', 'reinstall-server'])
    // the pair: with the product on it, "Reinstall" is in "danger"
    const stands = await card()
    expect(ids(stands.wrapper, 'danger')).toEqual([
      'reinstall',
      'destroy',
      'remove-server',
      'reinstall-server',
    ])
  })

  it('keeps "update the machine" inactive, with a phrase, when it is the latest', async () => {
    // changed by DM-238: the machine's update is at the machine's line
    // changed by FIX DM-344: a tile of "Do something", its phrase under it
    // changed by the owner's word 22.12: back at the machine's line, the
    // phrase its title
    const server = components('test')
    const latest = await card({
      ...server,
      components: { ...server.components, machine: { version: '0.1.13' } },
    })
    const button = latest.wrapper.get('[data-test="button-update-machine"]')
    expect((button.element as HTMLButtonElement).disabled).toBe(true)
    expect(button.attributes('title')).toBe(BUILT_IN.en?.comp.machine.latest_title)
    expect(button.element.closest('[data-test="fold-server"]')).not.toBeNull()
    const behind = await card(components('test'))
    expect(
      (behind.wrapper.get('[data-test="button-update-machine"]').element as HTMLButtonElement)
        .disabled,
    ).toBe(false)
    // a machine that says no components: its line and its update all the same
    const old = await card(standing('test'))
    expect(old.wrapper.find('[data-test="button-update-machine"]').exists()).toBe(true)
    expect(old.wrapper.find('[data-test="button-update-shop"]').exists()).toBe(false)
  })

  it('shows every container with its state and its buttons by state, in words', async () => {
    // changed by DM-238: every container in sight
    // changed by FIX DM-344 (the mock-up): a row a container -- its name, its
    // `<entry>:<service>`, its state, its buttons in words
    for (const server of [standing('test'), components('test')]) {
      const { wrapper } = await card(server)
      const worker = wrapper.get('[data-test="row-shop worker"]')
      expect(worker.text()).toContain('stopped')
      expect(worker.get('code').text()).toBe('shop:worker')
      // by the owner's word 22.12: a button of a row is a mark by its verb,
      // its word -- the button's name and title
      const named = (row: typeof worker) =>
        row
          .findAll('button')
          .map((b) => [b.attributes('aria-label'), b.get('svg').attributes('data-icon')])
      expect(named(worker)).toEqual([['Start', 'start']])
      const app = wrapper.get('[data-test="row-shop app"]')
      expect(named(app)).toEqual([
        ['Restart', 'restart'],
        ['Stop', 'stop'],
      ])
      expect(app.findAll('button').every((b) => b.attributes('title') !== undefined)).toBe(true)
      expect(wrapper.find('[data-test="row-store s3"]').exists()).toBe(true)
    }
  })

  it('says in the window that a server not connected makes the command wait', async () => {
    const away = await card({ ...standing('test'), reasons: ['no-heartbeat'] })
    await away.wrapper.get('[data-test="button-doctor"]').trigger('click')
    expect(away.wrapper.get('[data-test="dialog-offline"]').text()).toBe(
      BUILT_IN.en?.act.dialog.offline,
    )
    const here = await card()
    await here.wrapper.get('[data-test="button-doctor"]').trigger('click')
    expect(here.wrapper.find('[data-test="dialog-offline"]').exists()).toBe(false)
  })

  it('says a stop on prod may take the site away from people', async () => {
    const { wrapper } = await card(standing('prod'))
    await wrapper.get('[data-test="button-stop-shop-app"]').trigger('click')
    expect(wrapper.find('[data-test="dialog-warn"]').exists()).toBe(true)
    const test = await card(standing('test'))
    await test.wrapper.get('[data-test="button-stop-shop-app"]').trigger('click')
    expect(test.wrapper.find('[data-test="dialog-warn"]').exists()).toBe(false)
  })

  it('says in the history that the last check found the server behind its branch', async () => {
    const doctor = {
      run_id: '2026-11-26T09:00:00Z-a5b6',
      verb: 'doctor',
      started_at: '2026-11-26T09:00:00Z',
      ended_at: '2026-11-26T09:00:05Z',
      outcome: null,
      verdict: { result: 'incomplete', verified: true },
      running: false,
      started_by: { kind: 'timer' },
    }
    const found = (diff: unknown[]) => ({
      'GET /api/v1/servers/s1/runs': [doctor],
      'GET /api/v1/servers/s1/runs/2026-11-26T09:00:00Z-a5b6': {
        findings: { steps: [], doctor_diff: diff, incomplete: [] },
      },
    })
    const behind = await card(
      standing('test'),
      found([{ stack: 'shop', name: 'fetch_root', code: 'fetch_root:fetch', ref: 'dev' }]),
    )
    expect(behind.wrapper.get('[data-test="behind"]').text()).toContain(
      BUILT_IN.en?.server.behind_branch,
    )
    // changed by DM-238: the window of the product's update says the branch has
    // newer by what the box's mirror holds, not by the last check
    const mirror = await card(components('test'))
    // changed by DM-344 (п.4): the window's row of the branch says it
    await mirror.wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    expect(mirror.wrapper.get('[data-test="version-branch"]').text()).toContain(
      BUILT_IN.en?.comp.product.behind,
    )
    const clean = await card(standing('test'), found([]))
    expect(clean.wrapper.find('[data-test="behind"]').exists()).toBe(false)
  })

  it('shows the components: the product, a service, the machine with its parts, the packages (DM-238)', async () => {
    // changed by FIX DM-344 (the mock-up, "Inside"): a fold each, in the
    // snapshot's order, under the names the server gives -- the packages by
    // the passport's section, a slot by its slot
    const { wrapper } = await card(components('test'))
    const installed = wrapper.get('[data-test="installed"]')
    expect(installed.findAll('[data-test^="comp-"]').map((c) => c.attributes('data-test'))).toEqual(
      ['comp-shop', 'comp-store', 'comp-server', 'comp-packages'],
    )
    // the machine's parts: their state alone, no button
    const parts = wrapper.get('[data-test="comp-server"]')
    expect(parts.get('[data-test="row-agent"]').text()).toContain(BUILT_IN.en?.comp.part.agent)
    expect(parts.get('[data-test="row-timer:gc"]').text()).toContain(
      BUILT_IN.en?.comp.timer_state.active,
    )
    expect(parts.findAll('[data-test^="row-"] button')).toHaveLength(0)
    expect(wrapper.get('[data-test="note-server"]').text()).toContain('v0.1.13')
    // the packages: the instance, the branch, newer on it, the slot, the update
    const brand = wrapper.get('[data-test="comp-packages"]')
    expect(brand.get('summary .ti').text()).toBe('packages')
    expect(brand.text()).toContain('beta')
    expect(brand.text()).toContain(BUILT_IN.en?.comp.brand.behind)
    expect(brand.get('[data-test="row-skin"]').text()).toContain('fedcba9')
    expect(wrapper.get('[data-test="tile-update-packages"]').text()).toContain(
      BUILT_IN.en?.update.open,
    )
    // the product's line names its own version (the live check: not a service's)
    expect(wrapper.get('[data-test="comp-shop"]').text()).toContain('97634c4')
    expect(wrapper.get('[data-test="comp-store"]').text()).toContain('v4.2.0')
    // changed by DM-241: a one-off job's container -- said as one, no "Start"
    const jobbed = components('test')
    const [shop] = jobbed.stacks
    const withJob = await card({
      ...jobbed,
      stacks: [
        {
          ...shop,
          entries: [
            {
              ...shop!.entries[0]!,
              jobs: [
                {
                  job: 'run-once',
                  service: 'worker',
                  last: { result: 'ok', at: '2026-11-28T10:00:00Z' },
                },
              ],
            },
          ],
        },
        jobbed.stacks[1],
      ],
    })
    const worker = withJob.wrapper.get('[data-test="row-shop worker"]')
    expect(worker.text()).toContain('a one-off job · done')
    expect(worker.findAll('button')).toHaveLength(0)
    // the instance in the head (changed by FIX DM-344: "put another", a
    // button that did nothing yet, is gone with the old look)
    expect(wrapper.get('[data-test="instance"]').text()).toBe('beta')
    expect(wrapper.find('[data-test="put-instance"]').exists()).toBe(false)
    // who and when, as the machine says the run (DM-241): not in the history -- by its way
    expect(wrapper.get('[data-test="instance-set"]').text()).toContain('put by automatically')
    // a service tried at another version says so, and what the lock gives
    const tried = components('test')
    const trying = await card({
      ...tried,
      components: {
        ...tried.components,
        services: [{ stack: 'store', release: 'v4.3.0', locked: 'v4.2.0', tried: true }],
      },
    })
    expect(trying.wrapper.get('[data-test="comp-store"]').text()).toContain(
      'tried, the lock says v4.2.0',
    )
    expect(wrapper.get('[data-test="comp-store"]').text()).not.toContain('tried')
    // the pair: on prod no service update -- its tile says whose it is
    const prod = await card(components('prod'))
    expect(prod.wrapper.find('[data-test="button-update-store"]').exists()).toBe(false)
    expect(prod.wrapper.find('[data-test="tile-follows-store"]').exists()).toBe(true)
  })

  it('says what the live check of v0.1.5 found, in words (DM-241)', async () => {
    // a brand pinned by version: nothing to take (changed by DM-310: nothing
    // the passport asks). Changed by FIX DM-344 (the mock-up, "Update 1"):
    // nothing new -- no button, the tile says "Up to date"
    const server = components('test')
    const pinned = await card({
      ...server,
      components: {
        ...server.components,
        brand: server.components.brand.map((b) => ({ ...b, kind: 'tag', ref: 'v1.4.2' })),
      },
    })
    expect(pinned.wrapper.find('[data-test="tile-update-packages"]').exists()).toBe(false)
    expect(pinned.wrapper.get('[data-test="tile-packages"]').text()).toContain(
      BUILT_IN.en?.update.up_to_date,
    )
    // a machine behind: no "needs attention", the state is "working"
    const behind = await card({ ...server, reasons: ['machine-behind'] })
    expect(behind.wrapper.find('[data-test="reasons"]').exists()).toBe(false)
    // a machine updated green, before the fresh measure: awaited, not behind
    const updated = await card({
      ...server,
      machine_version: '0.1.12',
      reasons: ['machine-behind'],
      measured_at: '2026-11-28T23:19:00Z',
      verdict: {
        run_id: '2026-11-28T23:18:57Z-a1b2',
        verb: 'self-update',
        result: 'green',
        finished: '2026-11-28T23:19:55Z',
        verified: true,
      },
      machine_update: { from: '0.1.12', to: '0.1.13', run_id: '2026-11-28T23:18:57Z-a1b2' },
    })
    // changed by FIX DM-344: said in the note of the machine's fold
    expect(updated.wrapper.get('[data-test="note-server"]').text()).toContain(
      BUILT_IN.en?.fleet.awaiting_fresh,
    )
  })

  it('shows a server waiting for its box as such: its command, nothing else (DM-241)', async () => {
    const waiting = { ...head('test'), connected: false }
    const { wrapper } = await card(waiting, {
      'GET /api/v1/servers/s1/connect': {
        server: { id: 's1', name: 'alpha-test', role: 'test' },
        state: 'waiting',
        command: null,
        expires_at: '2099-01-01T00:00:00Z',
        registered_at: null,
        install: null,
      },
    })
    expect(wrapper.get('[data-test="server-state"]').text()).toContain(BUILT_IN.en?.connect.waits)
    expect(wrapper.find('[data-test="connect-box"]').exists()).toBe(true)
    for (const gone of ['installed', 'buttons', 'facts', 'runs', 'put-instance']) {
      expect(wrapper.find(`[data-test="${gone}"]`).exists(), gone).toBe(false)
    }
    // the pair: a connected server shows its card
    const connected = await card()
    expect(connected.wrapper.find('[data-test="connect-box"]').exists()).toBe(false)
    expect(connected.wrapper.find('[data-test="installed"]').exists()).toBe(true)
  })

  it('puts the version typed on test, the passport ref at first, none without it (DM-252)', async () => {
    // changed by DM-344 (п.4): no field -- the window's rows on test: the
    // newest out chosen, the one that runs, and the newest of the passport's
    // branch (`dev`); the one that runs is no update
    const { wrapper } = await card(components('test'))
    await wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    const rows = wrapper
      .findAll('[data-test^="version-"]')
      .map((row) => String(row.attributes('data-test')))
    expect(rows).toEqual(['version-newest', 'version-current', 'version-branch'])
    expect(wrapper.get('[data-test="version-branch"]').text()).toContain('dev')
    const go = () => wrapper.get('[data-test="update-go"]').element as HTMLButtonElement
    expect(go().disabled).toBe(false)
    await wrapper.get('[data-test="version-current"] input').setValue(true)
    expect(go().disabled).toBe(true) // what runs is no update
    await wrapper.get('[data-test="version-branch"] input').setValue(true)
    expect(go().disabled).toBe(false)
  })

  it('lists the backups, restores one of another server -- a move (DM-228)', async () => {
    const { wrapper, asked } = await card(standing('prod'))
    expect(wrapper.get('[data-test="backup-b1"]').text()).toContain('48.0 MB')
    // "take a backup" is the block's, out of the actions' data
    expect(wrapper.get('[data-test="backups"] [data-test="button-backup"]').text()).toBe(
      'Back up now',
    )
    expect(wrapper.find('[data-test="group-data"] [data-test="button-backup"]').exists()).toBe(
      false,
    )
    await wrapper.get('[data-test="backup-restore-open"]').trigger('click')
    expect(wrapper.get('[data-test="backup-restore"]').text()).toContain('a backup of alpha-prod')
    const go = () => wrapper.get('[data-test="restore-go"]').element as HTMLButtonElement
    expect(go().disabled).toBe(true)
    await wrapper.get('[data-test="choose-b2"]').setValue(true)
    expect(go().disabled).toBe(true) // a copy chosen, not yet "I understand"
    await wrapper.get('[data-test="restore-sure"]').setValue(true)
    expect(go().disabled).toBe(false)
    await wrapper.get('[data-test="restore-go"]').trigger('click')
    await flushPromises()
    // prod: the machine asks the server's name
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { verb: 'restore', args: { backup: 'panel:b2', confirm: 'alpha-test' }, confirmed: true },
    ])
    // the manual way: folded, its commands with no product's name
    expect(wrapper.find('[data-test="backups-manual"]').exists()).toBe(false)
    await wrapper.get('[data-test="backups-manual-open"]').trigger('click')
    expect(wrapper.get('[data-test="backups-manual"]').text()).toContain('pridem backup seal')
  })

  it('says the backup server is not set; one without restore has no restore (DM-228)', async () => {
    const plain = await card(standing('test'), {
      'GET /api/v1/servers/s1/backups': { store: false, own: [], others: [] },
      'GET /api/v1/servers/s1/verbs': ALL.filter((b) => b.verb !== 'restore'),
    })
    expect(plain.wrapper.find('[data-test="backups-no-store"]').exists()).toBe(true)
    expect(plain.wrapper.find('[data-test="backup-restore-open"]').exists()).toBe(false)
  })

  it('says the installation going, stopped, and a server on an old copy (DM-246)', async () => {
    const run = (extra: Partial<RunRow>): RunRow => ({
      run_id: '2026-12-02T10:00:00Z-ab01',
      verb: 'install',
      started_at: new Date(Date.now() - 4 * 60000).toISOString(),
      ended_at: null,
      outcome: null,
      verdict: null,
      running: true,
      started_by: { kind: 'panel', name: null },
      ...extra,
    })
    const going = await card(components('test'), {
      'GET /api/v1/servers/s1/runs': [run({})],
      'GET /api/v1/servers/s1/runs/2026-12-02T10:00:00Z-ab01': {
        progress: { done: 8, current: { name: 'build', stack: 'shop', index: 9, total: 31 } },
      },
    })
    await flushPromises()
    // changed by DM-252: "of M" by the machine's index and total
    expect(going.wrapper.get('[data-test="install-step"]').text()).toBe(
      'step 9 of 31 · 4 min going',
    )
    expect(going.wrapper.get('[data-test="install-now"]').text()).toContain('Now:')
    // the first installation: no parts of the machine on the card
    expect(going.wrapper.find('[data-test^="part-"]').exists()).toBe(false)
    going.wrapper.unmount()
    const red = run({
      running: false,
      ended_at: '2026-12-02T10:09:00Z',
      verdict: { result: 'red', verified: true },
      findings: {
        steps: [
          {
            phase: 'main',
            stack: 'shop',
            name: 'render_env',
            status: 'failed',
            reason: { code: 'render_env:missing', fields: 'asked.comms.X' },
            verify: null,
          },
        ],
        doctor_diff: null,
        incomplete: [],
      },
    })
    const stopped = await card(
      { ...components('test'), old_copy: { running: 1, newest: 3, why: 'down' } },
      { 'GET /api/v1/servers/s1/runs': [red] },
    )
    expect(stopped.wrapper.get('[data-test="install-stopped"]').text()).toContain(
      'The installation stopped at the step',
    )
    expect(stopped.wrapper.find('[data-test="install-retry"]').exists()).toBe(true)
    expect(stopped.wrapper.get('[data-test="old-copy"]').text()).toContain(
      'The server runs on the passport of version 1. It did not take the new one (version 3): down.',
    )
  })

  it('removes a server: only from the Panel, or destroy --all first (DM-252)', async () => {
    const owner = { ...ME, is_superadmin: true, store: 'primer-ops' }
    const { wrapper, asked } = await page(ServerView, { serverId: 's1' }, owner, {
      ...answers(standing('test'), {}),
      'DELETE /api/v1/servers/s1': { removed: false, command: { id: 'c9' } },
    })
    await wrapper.get('[data-test="remove-server"]').trigger('click')
    expect(wrapper.get('[data-test="remove-agent"]').text()).toContain('keeps knocking')
    const go = () => wrapper.get('[data-test="remove-go"]').element as HTMLButtonElement
    expect(go().disabled).toBe(true)
    await wrapper.get('[data-test="remove-destroy"]').setValue(true)
    await wrapper.get('[data-test="remove-sure"]').setValue(true)
    expect(go().disabled).toBe(false)
    await wrapper.get('[data-test="remove-go"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'DELETE').map((a) => a.body)).toEqual([
      { how: 'destroy', confirmed: true },
    ])
    // one without the permission servers sees no removal
    const member = { ...ME, is_superadmin: false, projects: [] }
    const plain = await page(ServerView, { serverId: 's1' }, member, answers(standing('test'), {}))
    expect(plain.wrapper.find('[data-test="remove-server"]').exists()).toBe(false)
  })

  it('says a removal going, and one whose teardown failed (DM-252)', async () => {
    const going = await card({
      ...standing('test'),
      removal: { command: 'c9', state: 'taken', run_id: null, result: null },
    })
    expect(going.wrapper.get('[data-test="removal"]').text()).toContain(BUILT_IN.en?.remove.going)
    expect(going.wrapper.find('[data-test="remove-server"]').exists()).toBe(false)
    const red = await card({
      ...standing('test'),
      removal: { command: 'c9', state: 'done', run_id: 'r1', result: 'red' },
    })
    expect(red.wrapper.get('[data-test="removal"]').text()).toContain(BUILT_IN.en?.remove.failed)
  })

  it('copies each chosen database, one command each, all chosen at first (DM-238)', async () => {
    const server = components('test')
    const both = {
      ...server,
      stacks: server.stacks.map((stack) => ({
        ...stack,
        entries: stack.entries.map((e) => ({ ...e, database: true })),
      })),
    }
    const { wrapper, asked, router } = await card(both)
    await wrapper.get('[data-test="button-db-dump"]').trigger('click')
    const boxes = wrapper.findAll('[data-test="choices"] input[type="checkbox"]')
    expect(boxes.map((b) => (b.element as HTMLInputElement).checked)).toEqual([true, true])
    await wrapper.get('[data-test="dialog-confirm"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { verb: 'db', args: { action: 'dump', stack: 'shop' }, confirmed: true },
      { verb: 'db', args: { action: 'dump', stack: 'store' }, confirmed: true },
    ])
    expect(router.currentRoute.value.name).toBe('command')
    // none chosen: nothing to confirm
    const again = await card(both)
    await again.wrapper.get('[data-test="button-db-dump"]').trigger('click')
    for (const box of again.wrapper.findAll('[data-test="choices"] input[type="checkbox"]')) {
      await box.setValue(false)
    }
    expect(
      (again.wrapper.get('[data-test="dialog-confirm"]').element as HTMLButtonElement).disabled,
    ).toBe(true)
  })

  // changed by DM-326 (the machine v0.1.29, rule 20): the version typed goes
  // into the passport, then "Apply on the server" with the service's line
  it('updates a service to the version typed, or the newest compatible (DM-238)', async () => {
    const typed = await card(components('test'), {
      'GET /api/v1/servers/s1/passport': {
        state: 'ready',
        base: 7,
        version: 7,
        fields: [],
        secrets: [],
        tls: [],
        rules: [],
        problems: [],
        apply: { version: 7, state: 'applied' },
        copy: { version: 7, behind: false, error: null, next_at: null },
        store: 'primer-ops',
        panel_key: 'k',
      },
      'PUT /api/v1/servers/s1/passport/field': { version: 8 },
    })
    // changed by DM-344 (п.4, Р3): the part's window -- the newest compatible
    // and the one that runs, the newest chosen, nothing typed; the one that
    // runs chosen -- no update; pressed -- into the passport, then one apply
    await typed.wrapper.get('[data-test="button-update-store"]').trigger('click')
    await flushPromises()
    const go = () => typed.wrapper.get('[data-test="update-go"]').element as HTMLButtonElement
    await typed.wrapper.get('[data-test="version-current"] input').setValue(true)
    expect(go().disabled).toBe(true)
    await typed.wrapper.get('[data-test="version-newest"] input').setValue(true)
    expect(go().disabled).toBe(false)
    await typed.wrapper.get('[data-test="update-go"]').trigger('click')
    await flushPromises()
    // changed by DM-375 (Р3): the whole `services.<stack>` -- a service is
    // exactly one of version and commit, a commit it stood on goes
    expect(typed.asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['services', 'store'], value: { version: '4.2.1' } },
    ])
    expect(typed.asked.filter((a) => a.method === 'POST').map((a) => a.path)).toEqual([
      '/api/v1/servers/s1/passport/apply',
    ])
  })

  it('titles a run by its action and says its outcome; an empty one yellow (DM-238)', async () => {
    const run = (id: string, verb: string, args: unknown, result: string, findings: unknown) => ({
      run_id: id,
      verb,
      started_at: '2026-11-28T10:00:00Z',
      ended_at: '2026-11-28T10:00:05Z',
      outcome: null,
      verdict: { result, verified: true },
      running: false,
      started_by: { kind: 'timer' },
      args,
      findings,
    })
    const off = {
      steps: [
        {
          phase: 'data',
          stack: 'b',
          name: 'backup_scope',
          status: 'ok',
          reason: null,
          verify: { policy: 'disabled' },
        },
      ],
      doctor_diff: null,
      incomplete: [],
    }
    const { wrapper } = await card(components('test'), {
      'GET /api/v1/servers/s1/runs': [
        run('2026-11-28T10:00:00Z-aa01', 'backup', {}, 'green', off),
        run(
          '2026-11-28T10:00:00Z-aa02',
          'db dump',
          { action: 'dump', stack: 'shop' },
          'green',
          null,
        ),
        run('2026-11-28T10:00:00Z-aa03', 'update', { component: 'brand' }, 'green', null),
      ],
    })
    const [backup, dump, brand] = wrapper.findAll('[data-test^="run-"]')
    expect(backup?.get('[data-test="says"]').text()).toContain(
      BUILT_IN.en?.outcome.backup_off.title,
    )
    // changed by FIX DM-344: the dot of the history's line
    expect(backup?.find('.d').classes()).toContain('half')
    expect(dump?.text()).toContain('Database copy of shop')
    // changed by the owner's word 21.12: the record names what was updated by
    // its name in the data -- the passport's section -- as the other records
    expect(brand?.text()).toContain('Update of packages')
  })

  it('shows the commands no run is made of yet first in the history', async () => {
    const { wrapper } = await card(standing('test'), {
      'GET /api/v1/servers/s1/commands': [
        {
          id: COMMAND,
          verb: 'doctor',
          state: 'queued',
          requested_by: 'me',
          requested_at: new Date().toISOString(),
          run_id: null,
        },
        {
          id: '1b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71',
          verb: 'gc',
          state: 'done',
          requested_by: 'me',
          requested_at: new Date().toISOString(),
          run_id: '2026-11-28T10:00:00Z-aa01',
        },
      ],
    })
    const rows = wrapper.findAll('[data-test^="pending-"]')
    expect(rows.map((r) => r.attributes('data-test'))).toEqual([`pending-${COMMAND}`])
    expect(rows[0]?.text()).toContain(BUILT_IN.en?.cmd.waiting)
    expect(rows[0]?.text()).toContain(BUILT_IN.en?.w.verb.doctor.done)
  })

  it('a server not seen is "not found"; no data is said so', async () => {
    const missing = await page(ServerView, { serverId: 'zz' }, ME, {})
    expect(missing.wrapper.find('[data-test="not-found"]').exists()).toBe(true)
    const { wrapper } = await card(head('test'))
    expect(wrapper.get('[data-test="stands"]').text()).toBe('no data')
    expect(wrapper.find('[data-test="no-runs"]').exists()).toBe(true)
  })

  it('shows a refusal of the API in the window', async () => {
    const { wrapper, router } = await card(standing('test'), {
      'POST /api/v1/servers/s1/commands': () =>
        new Response('{"error":{"class":"forbidden","message":"The permission db is needed"}}', {
          status: 403,
        }),
    })
    await press(wrapper, 'doctor')
    expect(wrapper.get('[data-test="error-class"]').text()).toBe('forbidden')
    expect(router.currentRoute.value.name).not.toBe('command')
  })

  it('says first that the machine was updated, from what to what (DM-221)', async () => {
    const id = '2026-11-28T23:18:57Z-a1b2'
    const updated = {
      ...head('test'),
      machine_version: '0.1.13',
      verdict: {
        run_id: id,
        verb: 'self-update',
        result: 'green',
        finished: '2026-11-28T23:19:55Z',
        verified: true,
      },
      machine_update: { from: '0.1.12', to: '0.1.13', run_id: id },
    }
    const run = {
      run_id: id,
      verb: 'self-update',
      started_at: '2026-11-28T23:18:57Z',
      ended_at: '2026-11-28T23:19:55Z',
      outcome: null,
      verdict: { result: 'green', verified: true },
      running: false,
      started_by: { kind: 'person', user_id: 'me', name: 'Me' },
    }
    const { wrapper } = await page(ServerView, { serverId: 's1' }, ME, {
      'GET /api/v1/servers/s1': updated,
      'GET /api/v1/servers/s1/runs': [run],
      'GET /api/v1/servers/s1/verbs': [],
      'GET /api/v1/servers/s1/key-wait': null,
    })
    const news = wrapper.get('[data-test="machine-news"]')
    expect(news.text()).toContain('The machine is updated: 0.1.12 → 0.1.13')
    expect(news.text()).toContain('updated by you')
    // the pair: once another action is the last, no news
    const later = await page(ServerView, { serverId: 's1' }, ME, {
      'GET /api/v1/servers/s1': { ...updated, verdict: { ...updated.verdict, run_id: 'other' } },
      'GET /api/v1/servers/s1/runs': [run],
      'GET /api/v1/servers/s1/verbs': [],
      'GET /api/v1/servers/s1/key-wait': null,
    })
    expect(later.wrapper.find('[data-test="machine-news"]').exists()).toBe(false)
  })

  it('says a run of two words by words, a commit by 7 signs (DM-221 fix 2)', async () => {
    const run = (id: string, verb: string) => ({
      run_id: id,
      verb,
      started_at: '2026-11-28T10:00:00Z',
      ended_at: '2026-11-28T10:00:05Z',
      outcome: null,
      verdict: { result: 'green', verified: true },
      running: false,
      started_by: { kind: 'timer' },
    })
    const { wrapper } = await card(standing('test'), {
      'GET /api/v1/servers/s1/runs': [
        run('2026-11-28T10:00:00Z-aa01', 'ssl renew'),
        run('2026-11-28T10:00:00Z-aa02', 'agent install'),
        run('2026-11-28T10:00:00Z-aa03', 'migrate-legacy'),
      ],
    })
    const runs = wrapper.get('[data-test="runs"]').text()
    expect(runs).not.toContain('w.verb')
    expect(runs).toContain(BUILT_IN.en?.w.verb.ssl_renew.done)
    expect(runs).toContain(BUILT_IN.en?.w.verb.agent_install.done)
    expect(runs).toContain('“migrate-legacy”')
    // changed by FIX DM-344: the stack's fold of "Inside"
    const stands = wrapper.get('[data-test="comp-shop"]').text()
    expect(stands).toContain('97634c4')
    expect(stands).not.toContain(HASH)
  })

  it('says on the card that the machine was already on its version (DM-221 B fix 3)', async () => {
    // A self-update to the version the box had: the card's news says so --
    // never "updated: 0.1.13 → 0.1.13". The pair: a real update keeps its arrow.
    const id = '2026-11-28T23:18:57Z-a1b2'
    const run = {
      run_id: id,
      verb: 'self-update',
      started_at: '2026-11-28T23:18:57Z',
      ended_at: '2026-11-28T23:19:55Z',
      outcome: null,
      verdict: { result: 'green', verified: true },
      running: false,
      started_by: { kind: 'person', user_id: 'me', name: 'Me' },
    }
    const card = (from: string) => ({
      ...head('test'),
      machine_version: '0.1.13',
      verdict: {
        run_id: id,
        verb: 'self-update',
        result: 'green',
        finished: '2026-11-28T23:19:55Z',
        verified: true,
      },
      machine_update: { from, to: '0.1.13', run_id: id },
    })
    const answered = (from: string) => ({
      'GET /api/v1/servers/s1': card(from),
      'GET /api/v1/servers/s1/runs': [run],
      'GET /api/v1/servers/s1/verbs': [],
      'GET /api/v1/servers/s1/key-wait': null,
    })
    const same = await page(ServerView, { serverId: 's1' }, ME, answered('0.1.13'))
    const news = same.wrapper.get('[data-test="machine-news"] b').text()
    expect(news).toBe('The machine was already on 0.1.13')
    expect(news).not.toContain('→')
    const real = await page(ServerView, { serverId: 's1' }, ME, answered('0.1.12'))
    expect(real.wrapper.get('[data-test="machine-news"] b').text()).toBe(
      'The machine is updated: 0.1.12 → 0.1.13',
    )
  })

  it('test_probe_DM_249_front_history_marked_via_assistant', async () => {
    const mark = BUILT_IN.en?.w.by.mcp ?? ''
    const row = (id: string, started_by: unknown) => ({
      run_id: id,
      verb: 'doctor',
      started_at: '2026-11-28T10:00:00Z',
      ended_at: '2026-11-28T10:01:00Z',
      outcome: 'finished',
      running: false,
      verdict: { result: 'green', exit_code: 0, verified: true },
      started_by,
    })
    const queued = (id: string, by: string, via: string) => ({
      id,
      verb: 'doctor',
      state: 'queued',
      requested_by: by,
      via,
      requested_at: new Date().toISOString(),
      run_id: null,
    })
    const { wrapper } = await card(standing('test'), {
      'GET /api/v1/servers/s1/runs': [
        row('r-mine', { kind: 'person', user_id: 'me', name: 'Me', via: 'mcp' }),
        row('r-other', { kind: 'person', user_id: 'u2', name: 'Bo', via: 'mcp' }),
        row('r-button', { kind: 'person', user_id: 'u2', name: 'Bo', via: 'panel' }),
        row('r-none', { kind: 'person', user_id: 'u2', name: 'Bo', via: null }),
        row('r-timer', { kind: 'timer', via: null }),
      ],
      'GET /api/v1/servers/s1/commands': [
        queued('c-mine', 'me', 'mcp'),
        queued('c-other', 'u2', 'mcp'),
        queued('c-button', 'me', 'panel'),
      ],
    })
    const text = (id: string) => wrapper.get(`[data-test="${id}"]`).text()
    expect(text('run-r-mine')).toContain(`${BUILT_IN.en?.w.by.you} · ${mark}`)
    expect(text('run-r-other')).toContain(`Bo · ${mark}`)
    for (const id of ['run-r-button', 'run-r-none', 'run-r-timer', 'pending-c-button']) {
      expect(text(id)).not.toContain(mark)
    }
    expect(text('run-r-button')).toContain('Bo')
    expect(text('pending-c-mine')).toContain(`${BUILT_IN.en?.w.by.you} · ${mark}`)
    expect(text('pending-c-other')).toContain(mark)
    expect(text('pending-c-other')).not.toContain(BUILT_IN.en?.w.by.you ?? '?')
  })
})

describe('DM-394', () => {
  it('test_probe_DM_394_update_button_follows_the_going', async () => {
    // A button's update refused while an update of the server goes (409,
    // DM-394): the card leads to the page of the one going, as "Apply" does,
    // and shows no error -- its command's page; a run of the console with
    // no command -- the run's page. The pair: another refusal is shown.
    const refusal =
      (beside: Record<string, unknown>, status = 409) =>
      () =>
        new Response(
          JSON.stringify({
            error: { class: 'conflict', message: 'already running' },
            ...beside,
          }),
          { status },
        )
    const going = 'c0ffee00-0000-4000-8000-000000000394'
    const { wrapper, router } = await card(components('test'), {
      'POST /api/v1/servers/s1/commands': refusal({
        id: going,
        run_url: `https://panel.example/servers/s1/commands/${going}`,
      }),
    })
    await press(wrapper, 'update-brand')
    expect(router.currentRoute.value.name).toBe('command')
    expect(router.currentRoute.value.params).toEqual({ serverId: 's1', commandId: going })
    expect(wrapper.find('[data-test="api-error"]').exists()).toBe(false)
    const run = '2026-12-24T10:00:00Z-ab12'
    const console_ = await card(components('test'), {
      'POST /api/v1/servers/s1/commands': refusal({
        id: null,
        run_url: `https://panel.example/servers/s1/runs/${run}`,
      }),
    })
    await press(console_.wrapper, 'update-brand')
    expect(console_.router.currentRoute.value.name).toBe('run')
    expect(console_.router.currentRoute.value.params).toEqual({ serverId: 's1', runId: run })
    const other = await card(components('test'), {
      'POST /api/v1/servers/s1/commands': refusal({}),
    })
    await press(other.wrapper, 'update-brand')
    expect(other.router.currentRoute.value.name).not.toBe('command')
    expect(other.wrapper.find('[data-test="api-error"]').exists()).toBe(true)
  })
})
