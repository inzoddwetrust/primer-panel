import { BUILT_IN } from '../texts'
import { describe, expect, it } from 'vitest'
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import ServerView from './ServerView.vue'
import { page } from '../testing'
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
  button('db', { name: 'when' }),
  button('backup'),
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

function answers(server: unknown, extra: Record<string, unknown> = {}) {
  return {
    'GET /api/v1/servers/s1': server,
    'GET /api/v1/servers/s1/runs': [],
    'GET /api/v1/servers/s1/commands': [],
    'GET /api/v1/servers/s1/verbs': ALL,
    'GET /api/v1/servers/s1/releases': RELEASES,
    'GET /api/v1/servers/s1/copies': [COPY],
    'GET /api/v1/servers/s1/key-wait': null,
    'POST /api/v1/servers/s1/commands': { id: COMMAND, state: 'queued', run_id: null },
    ...extra,
  }
}

async function card(server: unknown = standing('test'), extra: Record<string, unknown> = {}) {
  return page(ServerView, { serverId: 's1' }, ME, answers(server, extra))
}

// Press a button, tick what is dangerous, confirm; what was posted.
async function press(wrapper: VueWrapper, id: string): Promise<void> {
  await wrapper.get(`[data-test="button-${id}"]`).trigger('click')
  const tick = wrapper.find('[data-test="understand"] input')
  if (tick.exists()) await tick.setValue(true)
  await wrapper.get('[data-test="dialog-confirm"]').trigger('click')
  await flushPromises()
}

function ids(wrapper: VueWrapper, group: string): string[] {
  return wrapper
    .get(`[data-test="group-${group}"]`)
    .findAll('button')
    .map((b) => String(b.attributes('data-test')).replace(/^button-/, ''))
}

describe('a server’s card', () => {
  it('test_probe_DM_155_each_button_queues_its_own_verb', async () => {
    // Changed by DM-229, by the dispatcher's word: the hooks of the old form
    // (`command`, `queue`, a field per argument) are gone with it; every
    // button of the card -- now through its window -- still queues its own
    // verb with its own arguments, written out.
    const expected: Record<
      string,
      Record<string, { verb: string; args: Record<string, unknown> }>
    > = {
      test: {
        update: { verb: 'update', args: {} },
        seed: { verb: 'seed', args: { list_: true } },
        doctor: { verb: 'doctor', args: {} },
        'self-update': { verb: 'self-update', args: { tag: 'v0.1.13' } },
        gc: { verb: 'gc', args: {} },
        backup: { verb: 'backup', args: {} },
        'db-dump': { verb: 'db', args: { action: 'dump', stack: 'shop' } },
        'db-restore': {
          verb: 'db',
          args: { action: 'restore', stack: 'shop', dump: COPY.path, confirm: 'alpha-test' },
        },
        reinstall: { verb: 'reinstall', args: { confirm: 'alpha-test' } },
        destroy: { verb: 'destroy', args: { confirm: 'alpha-test' } },
        'restart-shop': { verb: 'restart', args: { stack: 'shop' } },
        'stop-shop': { verb: 'stop', args: { stack: 'shop' } },
        'restart-shop-app': { verb: 'restart', args: { stack: 'shop', service: 'app' } },
        'stop-shop-app': { verb: 'stop', args: { stack: 'shop', service: 'app' } },
        'start-shop-worker': { verb: 'start', args: { stack: 'shop', service: 'worker' } },
        'restart-store': { verb: 'restart', args: { stack: 'store' } },
        'stop-store': { verb: 'stop', args: { stack: 'store' } },
        'restart-store-s3': { verb: 'restart', args: { stack: 'store', service: 's3' } },
        'stop-store-s3': { verb: 'stop', args: { stack: 'store', service: 's3' } },
      },
      prod: {
        deploy: { verb: 'deploy', args: { ref: 'v1.2.0' } },
        rollback: { verb: 'rollback', args: {} },
      },
    }
    for (const [role, buttons] of Object.entries(expected)) {
      const { wrapper } = await card(standing(role))
      const shown = wrapper
        .findAll('button[data-test^="button-"]')
        .map((b) => String(b.attributes('data-test')).replace(/^button-/, ''))
      for (const [id, body] of Object.entries(buttons)) {
        expect(shown).toContain(id)
        const { wrapper: fresh, asked } = await card(standing(role))
        await press(fresh, id)
        const posts = asked.filter((a) => a.method === 'POST').map((a) => a.body)
        expect(posts, id).toEqual([{ ...body, confirmed: true }])
      }
    }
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

  it('has the buttons of its role: test -- the latest code; prod -- a version', async () => {
    const test = await card(standing('test'))
    expect(ids(test.wrapper, 'product')).toEqual(['update', 'seed'])
    expect(test.wrapper.get('[data-test="group-product"]').text()).toContain(
      BUILT_IN.en?.act.note.no_rollback,
    )
    const prod = await card(standing('prod'))
    expect(ids(prod.wrapper, 'product')).toEqual(['deploy', 'rollback'])
    expect(prod.wrapper.get('[data-test="button-deploy"]').text()).toBe('Deploy Alpha v1.2.0')
    expect(prod.wrapper.get('[data-test="button-rollback"]').text()).toBe('Roll back to v1.0.0')
    // no "check the state", no "more", no form
    for (const wrapper of [test.wrapper, prod.wrapper]) {
      expect(wrapper.find('[data-test="button-status"]').exists()).toBe(false)
      expect(wrapper.find('details.more').exists()).toBe(false)
      expect(wrapper.find('form').exists()).toBe(false)
    }
  })

  it('offers "Install" alone on a server with nothing on it', async () => {
    const { wrapper } = await card({ ...standing('test'), stacks: [] })
    expect(ids(wrapper, 'product')).toEqual(['install'])
    expect(wrapper.find('[data-test="group-data"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="group-danger"]').exists()).toBe(false)
    // the pair: with the product on it, "Reinstall" is in "danger"
    const stands = await card()
    expect(ids(stands.wrapper, 'danger')).toEqual(['reinstall', 'destroy'])
  })

  it('keeps "update the machine" inactive, with a phrase, when it is the latest', async () => {
    const latest = await card({ ...standing('test'), machine_version: '0.1.13' })
    const button = latest.wrapper.get('[data-test="button-self-update"]')
    expect((button.element as HTMLButtonElement).disabled).toBe(true)
    expect(latest.wrapper.get('[data-test="why-self-update"]').text()).toBe(
      'The machine is the latest: 0.1.13.',
    )
    const behind = await card()
    expect(
      (behind.wrapper.get('[data-test="button-self-update"]').element as HTMLButtonElement)
        .disabled,
    ).toBe(false)
  })

  it('shows the containers with their states and buttons by state', async () => {
    const { wrapper } = await card()
    const worker = wrapper.get('[data-test="container-shop-worker"]')
    expect(worker.text()).toContain('stopped')
    expect(worker.findAll('button').map((b) => b.text())).toEqual(['Start'])
    const app = wrapper.get('[data-test="container-shop-app"]')
    expect(app.findAll('button').map((b) => b.text())).toEqual(['Restart', 'Stop'])
    // the root's containers are open, a service's are folded
    expect(wrapper.findAll('details.ctrs').map((d) => d.attributes('open') !== undefined)).toEqual([
      true,
      false,
    ])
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
    expect(behind.wrapper.get('[data-test="behind"]').text()).toBe(
      BUILT_IN.en?.server.behind_branch,
    )
    // and the window of the update says so
    await behind.wrapper.get('[data-test="button-update"]').trigger('click')
    expect(behind.wrapper.findAll('[data-test="dialog-line"]').map((l) => l.text())).toContain(
      BUILT_IN.en?.act.dialog.update.behind,
    )
    const clean = await card(standing('test'), found([]))
    expect(clean.wrapper.find('[data-test="behind"]').exists()).toBe(false)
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
    expect(runs).toContain('«migrate-legacy»')
    const stands = wrapper.get('[data-test="stands"]').text()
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
})
