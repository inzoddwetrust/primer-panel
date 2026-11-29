import { BUILT_IN } from '../texts'
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import ServerView from './ServerView.vue'
import { page } from '../testing'
import type { Button } from '../server'

const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
}

function head(role: string) {
  return {
    id: 's1',
    name: 'velo-test',
    role,
    project: { id: 'pa', slug: 'velo', name: 'Velo', kind: 'product' },
    heartbeat_at: null,
    machine_version: null as string | null,
    machine_release: '0.1.9',
    verdict: null,
    stacks: null,
    health: null,
    ssl: null,
    measured_at: null,
    reasons: [],
  }
}

const NONE = { type: 'object', properties: {} }
// The buttons as the API gives them, written out.
function buttons(sure: boolean): Button[] {
  return [
    {
      verb: 'status',
      preset: {},
      schema: NONE,
      positionals: [],
      sure: false,
      name: 'never',
      destructive_options: {},
      sure_below: null,
    },
    {
      verb: 'ssl',
      preset: { action: 'renew' },
      schema: NONE,
      positionals: [],
      sure,
      name: 'never',
      destructive_options: {},
      sure_below: null,
    },
    {
      verb: 'deploy',
      preset: {},
      schema: { type: 'object', properties: { ref: { type: 'string' } }, required: ['ref'] },
      positionals: ['ref'],
      sure,
      name: 'never',
      destructive_options: {},
      sure_below: null,
    },
    {
      verb: 'db',
      preset: {},
      schema: {
        type: 'object',
        properties: {
          action: { enum: ['dump', 'restore'], type: 'string' },
          stack: { type: 'string' },
        },
        required: ['action', 'stack'],
      },
      positionals: ['action', 'stack'],
      sure,
      name: 'when',
      destructive_options: { action: ['restore'] },
      sure_below: null,
    },
    {
      verb: 'destroy',
      preset: {},
      schema: { type: 'object', properties: { all: { type: 'boolean' } } },
      positionals: [],
      sure,
      name: 'always',
      destructive_options: {},
      sure_below: null,
    },
    {
      verb: 'self-update',
      preset: {},
      schema: {
        type: 'object',
        properties: { tag: { type: 'string', enum: ['v0.1.12', 'v0.1.13'] } },
        required: ['tag'],
      },
      positionals: ['tag'],
      sure,
      name: 'never',
      destructive_options: {},
      sure_below: 'tag',
    },
    {
      verb: 'verb',
      preset: {},
      schema: { type: 'object', properties: { name: { type: 'string' } }, required: ['name'] },
      positionals: ['name'],
      sure,
      name: 'ask',
      destructive_options: {},
      sure_below: null,
    },
  ]
}

function answers(role: string, sure: boolean) {
  return {
    'GET /api/v1/servers/s1': head(role),
    'GET /api/v1/servers/s1/runs': [],
    'GET /api/v1/servers/s1/verbs': buttons(sure),
    'POST /api/v1/servers/s1/commands': { id: 'c1', state: 'queued' },
  }
}

async function card(role = 'test', sure = false) {
  return page(ServerView, { serverId: 's1' }, ME, answers(role, sure))
}

describe('a server’s card', () => {
  it('test_probe_DM_155_each_button_queues_its_own_verb', async () => {
    // Every kind of button sends exactly its verb and its arguments: none, a
    // preset, a form, a destructive one by the typed name, a project verb.
    // Changed by DM-202: ssl status is no button (it writes no verdict), so
    // the button with a preset is ssl renew.
    const { wrapper, asked } = await card()
    const posts = () => asked.filter((a) => a.method === 'POST').map((a) => a.body)

    await wrapper.get('[data-test="button-status"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()

    await wrapper.get('[data-test="button-ssl renew"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()

    await wrapper.get('[data-test="button-deploy"]').trigger('click')
    await wrapper.get('[data-test="field-ref"] input').setValue('v1.2.0')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()

    await wrapper.get('[data-test="button-db"]').trigger('click')
    await wrapper.get('[data-test="field-action"] select').setValue('restore')
    await wrapper.get('[data-test="field-stack"] input').setValue('velo')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await wrapper.get('[data-test="confirm-input"]').setValue('velo-test')
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()

    await wrapper.get('[data-test="button-verb"]').trigger('click')
    await wrapper.get('[data-test="field-name"] input').setValue('hello')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()

    expect(posts()).toEqual([
      { verb: 'status', args: {}, confirmed: false },
      { verb: 'ssl', args: { action: 'renew' }, confirmed: false },
      { verb: 'deploy', args: { ref: 'v1.2.0' }, confirmed: false },
      {
        verb: 'db',
        args: { action: 'restore', stack: 'velo', confirm: 'velo-test' },
        confirmed: true,
      },
      { verb: 'verb', args: { name: 'hello' }, confirmed: false },
    ])
  })

  it('goes nowhere until the server’s name is typed exactly', async () => {
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-destroy"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    const yes = wrapper.get('[data-test="confirm-yes"]')
    for (const typed of ['Velo-test', ' velo-test', 'velo-test ', 'velo-tes']) {
      await wrapper.get('[data-test="confirm-input"]').setValue(typed)
      expect((yes.element as HTMLButtonElement).disabled).toBe(true)
    }
    await wrapper.get('[data-test="confirm-no"]').trigger('click')
    await flushPromises()
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
  })

  it('asks for the name of a project verb the person says is destructive', async () => {
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-verb"]').trigger('click')
    await wrapper.get('[data-test="field-name"] input').setValue('wipe')
    await wrapper.get('[data-test="ask"] input').setValue(true)
    await wrapper.get('[data-test="command"]').trigger('submit')
    await wrapper.get('[data-test="confirm-input"]').setValue('velo-test')
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(asked.find((a) => a.method === 'POST')?.body).toEqual({
      verb: 'verb',
      args: { name: 'wipe', confirm: 'velo-test' },
      confirmed: true,
    })
  })

  it('asks "are you sure?" on prod, and only there', async () => {
    const { wrapper, asked } = await card('prod', true)
    await wrapper.get('[data-test="button-deploy"]').trigger('click')
    await wrapper.get('[data-test="field-ref"] input').setValue('v2')
    await wrapper.get('[data-test="command"]').trigger('submit')
    expect(wrapper.find('[data-test="confirm-input"]').exists()).toBe(false)
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(asked.find((a) => a.method === 'POST')?.body).toEqual({
      verb: 'deploy',
      args: { ref: 'v2' },
      confirmed: true,
    })
    // reading on prod: no question
    await wrapper.get('[data-test="button-status"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="confirm"]').exists()).toBe(false)
  })

  it('asks "are you sure?" for a rollback of the machine, on test too (DM-218)', async () => {
    const answered = answers('test', false)
    answered['GET /api/v1/servers/s1'] = { ...head('test'), machine_version: '0.1.13' }
    const { wrapper, asked } = await page(ServerView, { serverId: 's1' }, ME, answered)
    await wrapper.get('[data-test="button-self-update"]').trigger('click')
    await wrapper.get('[data-test="field-tag"] select').setValue('v0.1.12')
    await wrapper.get('[data-test="command"]').trigger('submit')
    expect(wrapper.find('[data-test="confirm"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="confirm-input"]').exists()).toBe(false) // no name
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(asked.find((a) => a.method === 'POST')?.body).toEqual({
      verb: 'self-update',
      args: { tag: 'v0.1.12' },
      confirmed: true,
    })
  })

  it('the pair: a release up, or the same, goes with no question', async () => {
    for (const tag of ['v0.1.13', 'v0.1.12']) {
      const answered = answers('test', false)
      answered['GET /api/v1/servers/s1'] = { ...head('test'), machine_version: '0.1.12' }
      const { wrapper, asked } = await page(ServerView, { serverId: 's1' }, ME, answered)
      await wrapper.get('[data-test="button-self-update"]').trigger('click')
      await wrapper.get('[data-test="field-tag"] select').setValue(tag)
      await wrapper.get('[data-test="command"]').trigger('submit')
      await flushPromises()
      expect(wrapper.find('[data-test="confirm"]').exists()).toBe(false)
      expect(asked.find((a) => a.method === 'POST')?.body).toEqual({
        verb: 'self-update',
        args: { tag },
        confirmed: false,
      })
      wrapper.unmount()
    }
  })

  it('keeps a required field required', async () => {
    const { wrapper, asked } = await card()
    await wrapper.get('[data-test="button-deploy"]').trigger('click')
    expect(wrapper.find('[data-test="field-ref"] [data-test="required"]').exists()).toBe(true)
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()
    expect(asked.some((a) => a.method === 'POST')).toBe(false)
    // changed by DM-221: an error the page made itself is its own phrase
    expect(wrapper.get('[data-test="error-phrase"]').text()).toBe(BUILT_IN.en?.server.required)
  })

  it('a server not seen is "not found"; no data is said so', async () => {
    const missing = await page(ServerView, { serverId: 'zz' }, ME, {})
    expect(missing.wrapper.find('[data-test="not-found"]').exists()).toBe(true)
    const { wrapper } = await card()
    expect(wrapper.get('[data-test="stands"]').text()).toBe('no data')
    expect(wrapper.find('[data-test="no-runs"]').exists()).toBe(true)
  })

  it('shows a refusal of the API', async () => {
    const { wrapper } = await page(ServerView, { serverId: 's1' }, ME, {
      ...answers('test', false),
      'POST /api/v1/servers/s1/commands': () =>
        new Response('{"error":{"class":"forbidden","message":"The permission db is needed"}}', {
          status: 403,
        }),
    })
    await wrapper.get('[data-test="button-status"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="error-class"]').text()).toBe('forbidden')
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

  it('says a run of two words and a queued one by words, a commit by 7 signs (DM-221 fix 2)', async () => {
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
    const hash = '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708'
    const { wrapper } = await page(ServerView, { serverId: 's1' }, ME, {
      ...answers('test', false),
      'GET /api/v1/servers/s1': {
        ...head('test'),
        stacks: [{ stack: 'velo', release: hash, services: [] }],
      },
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
    expect(stands).not.toContain(hash)
  })

  it("says what it queued in words, not by the machine's name (DM-221 fix 2)", async () => {
    const { wrapper } = await page(ServerView, { serverId: 's1' }, ME, answers('test', false))
    await wrapper.get('[data-test="button-status"]').trigger('click')
    await wrapper.get('[data-test="command"]').trigger('submit')
    await flushPromises()
    const queued = wrapper.get('[data-test="queued"]').text()
    expect(queued).toContain(BUILT_IN.en?.w.verb.status.do)
    expect(queued).not.toMatch(/ status$/)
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
