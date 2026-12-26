import { BUILT_IN } from '../texts'
import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import AddServerView from './AddServerView.vue'
import { API_CLIENT } from '../api/client'
import { RUNTIME_CONFIG } from '../config-key'
import { createPanelI18n } from '../i18n'
import { createPanelRouter } from '../router'
import { fakeApi, type Answer } from '../testing'

// A new server by its passport (DM-157; changed by DM-241, board "Подключить
// сервер"): the file dropped, checked by the machine, kept, one command.

const en = BUILT_IN.en
const TOKEN = 'tok-0123456789abcdef0123456789abcdef'
const SID = '00000000-0000-0000-0000-0000000000b1'
const COMMAND =
  ' curl -fsSLO https://github.com/inzoddwetrust/primer/releases/download/v0.1.25/install.sh' +
  ` && PRIDEM_REGISTER_TOKEN=${TOKEN} PRIDEM_PANEL=https://api.example.com bash install.sh`
const CHECK = 'POST /api/v1/projects/pa/servers/check'
const CREATE = 'POST /api/v1/projects/pa/servers'
const GOOD = {
  problems: [],
  name: 'alpha-test-1',
  role: 'test',
  domains: { frontend: 'test.alpha.example', api: 'api-test.alpha.example' },
  packages: ['look'],
  // changed by DM-244: the passport's secrets, none in this one
  secrets: [],
}
const MADE = {
  server: { id: SID, name: 'alpha-test-1', role: 'test' },
  state: 'waiting',
  command: COMMAND,
  expires_at: '2099-01-01T00:00:00Z',
  registered_at: null,
  install: null,
}
const PASSPORT = 'schema: 1\nserver:\n  name: alpha-test-1\n'

async function view(answers: Record<string, Answer>) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createPanelRouter(createMemoryHistory())
  await router.push('/projects')
  const api = fakeApi(answers)
  const wrapper = mount(AddServerView, {
    props: { projectId: 'pa' },
    global: {
      plugins: [pinia, router, createPanelI18n()],
      provide: {
        [API_CLIENT as symbol]: api.client,
        [RUNTIME_CONFIG as symbol]: {
          apiOrigin: 'https://api.example.com',
        },
      },
    },
  })
  return { wrapper, asked: api.asked }
}

async function drop(wrapper: Awaited<ReturnType<typeof view>>['wrapper'], text = PASSPORT) {
  const file = new File([text], 'passport.yaml', { type: 'application/yaml' })
  await wrapper.get('[data-test="drop"]').trigger('drop', { dataTransfer: { files: [file] } })
  await flushPromises()
}

describe('a new server by its passport', () => {
  it('test_probe_DM_157_command_has_release_and_token', async () => {
    // Changed by DM-229, by the dispatcher's word: names of the data are neutral.
    // Changed by DM-241, by the dispatcher's word: the command comes once the
    // passport is kept -- the same claim: the token is in the environment,
    // never an argument; the command is the pinned release's install.sh; it
    // starts with a space (out of root's bash history).
    const { wrapper } = await view({
      [CHECK]: GOOD,
      [CREATE]: MADE,
      [`GET /api/v1/servers/${SID}/connect`]: { ...MADE, command: null },
    })
    await drop(wrapper)
    await wrapper.get('[data-test="save"]').trigger('click')
    await flushPromises()
    const command = wrapper.get('[data-test="command"]').element.textContent ?? ''
    expect(command).toBe(COMMAND)
    expect(command.startsWith(' ')).toBe(true)
    expect(command).toContain(`PRIDEM_REGISTER_TOKEN=${TOKEN} `)
    expect(command).not.toMatch(/--token/)
    expect(command).toContain('/releases/download/v0.1.25/install.sh')
    wrapper.unmount()
  })

  it('checks the dropped passport and says the server it makes', async () => {
    const { wrapper, asked } = await view({ [CHECK]: GOOD })
    await drop(wrapper)
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { passport: PASSPORT },
    ])
    // changed by DM-244, the customer's comfort: the passport said in one line
    // where the frame was -- name, role, domains, brand; "replace" and "remove"
    expect(wrapper.get('[data-test="added-what"]').text()).toBe(
      'alpha-test-1 · test · test.alpha.example · api-test.alpha.example · brand look',
    )
    expect(wrapper.find('[data-test="drop"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="replace-file"]').exists()).toBe(true)
    // nothing kept until "save"
    expect(asked.some((a) => a.path.endsWith('/servers') && a.method === 'POST')).toBe(false)
  })

  it('says the problems in words, keeps nothing, takes the file again', async () => {
    const { wrapper, asked } = await view({
      [CHECK]: {
        ...GOOD,
        problems: [
          { path: 'product.repo', code: 'product-mismatch' },
          { path: 'server.name', code: 'no-such-rule-yet' },
          { path: 'product.ref', code: 'R4.ref-tag' },
        ],
      },
    })
    await drop(wrapper)
    const problems = wrapper.get('[data-test="problems"]').text()
    expect(problems).toContain(en?.connect.problem['product-mismatch'])
    expect(problems).toContain(en?.connect.rule)
    // a rule of the machine: its own words, the field named by them (DM-241)
    expect(problems).toContain(
      'product.ref: passport rule 4: on roles prod and preview product.ref is a release tag vX.Y.Z',
    )
    expect(wrapper.find('[data-test="save"]').exists()).toBe(false)
    // changed by DM-244, the customer's comfort: the frame goes once a file is
    // taken; "remove" brings it back for another
    expect(wrapper.find('[data-test="drop"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="added"]').exists()).toBe(true)
    await wrapper.get('[data-test="remove-file"]').trigger('click')
    expect(wrapper.find('[data-test="drop"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="problems"]').exists()).toBe(false)
    expect(asked.filter((a) => a.method === 'POST')).toHaveLength(1)
  })

  it('asks every secret of asked, saves only with all typed, sends them (DM-244)', async () => {
    const { wrapper, asked } = await view({
      [CHECK]: { ...GOOD, secrets: ['comms.TELEGRAM_BOT_TOKEN', 'comms.ZOOM_SECRET'] },
      [CREATE]: MADE,
      [`GET /api/v1/servers/${SID}/connect`]: { ...MADE, command: null },
    })
    await drop(wrapper)
    const save = () => wrapper.get('[data-test="save"]').element as HTMLButtonElement
    expect(save().disabled).toBe(true)
    expect(wrapper.get('[data-test="secrets-left"]').text()).toBe('Left to type: 2')
    // changed by DM-235: the field of a secret is one line that grows (a textarea)
    const field = (path: string) => wrapper.get(`[data-test="ask-${path}"] textarea`)
    // changed by DM-244, the customer's comfort: plain text while typed
    // (changed by DM-235: a textarea -- never a password field)
    expect(field('comms.TELEGRAM_BOT_TOKEN').element.tagName).toBe('TEXTAREA')
    await field('comms.TELEGRAM_BOT_TOKEN').setValue('typed-telegram-token-0123')
    expect(save().disabled).toBe(true)
    await field('comms.ZOOM_SECRET').setValue('typed-zoom-secret-0123456')
    expect(save().disabled).toBe(false)
    await wrapper.get('[data-test="save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)[1]).toEqual({
      passport: PASSPORT,
      secrets: {
        'comms.TELEGRAM_BOT_TOKEN': 'typed-telegram-token-0123',
        'comms.ZOOM_SECRET': 'typed-zoom-secret-0123456',
      },
    })
    // no value left anywhere on the screen
    expect(wrapper.html()).not.toContain('typed-zoom-secret-0123456')
    wrapper.unmount()
  })

  it('offers the project’s secrets, the same role first, a deleted server said (DM-310)', async () => {
    const { wrapper } = await view({
      [CHECK]: { ...GOOD, secrets: ['comms.TELEGRAM_BOT_TOKEN', 'comms.ZOOM_SECRET'] },
      'GET /api/v1/projects/pa/secrets': [
        {
          path: 'comms.TELEGRAM_BOT_TOKEN',
          value: 'tg-prod',
          server: 'a-prod',
          role: 'prod',
          deleted: false,
        },
        {
          path: 'comms.TELEGRAM_BOT_TOKEN',
          value: 'tg-gone',
          server: 'old-test',
          role: null,
          deleted: true,
        },
        {
          path: 'comms.TELEGRAM_BOT_TOKEN',
          value: 'tg-test',
          server: 'z-test',
          role: 'test',
          deleted: false,
        },
      ],
    })
    await drop(wrapper)
    const offers = wrapper.findAll('[data-test="offer-comms.TELEGRAM_BOT_TOKEN"]')
    expect(offers.map((o) => o.text())).toEqual([
      'Known in the project: from z-test (test)Use',
      'Known in the project: from a-prod (production)Use',
      'Known in the project: from old-test (deleted)Use',
    ])
    await offers[0]!.get('button').trigger('click')
    // changed by DM-235: the field of a secret is one line that grows (a textarea)
    const field = wrapper.get('[data-test="ask-comms.TELEGRAM_BOT_TOKEN"] textarea')
    expect((field.element as HTMLTextAreaElement).value).toBe('tg-test')
    // the pair: a secret no server of the project had -- nothing offered
    expect(wrapper.find('[data-test="offer-comms.ZOOM_SECRET"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('takes no file over 1 MiB', async () => {
    const { wrapper, asked } = await view({ [CHECK]: GOOD })
    await drop(wrapper, 'x'.repeat(1024 * 1024 + 1))
    expect(wrapper.find('[data-test="too-big"]').exists()).toBe(true)
    expect(asked.filter((a) => a.method === 'POST')).toHaveLength(0)
  })

  it('waits for the box, and shows its steps once it registered', async () => {
    const { wrapper } = await view({
      [CHECK]: GOOD,
      [CREATE]: MADE,
      [`GET /api/v1/servers/${SID}/connect`]: {
        ...MADE,
        command: null,
        state: 'registered',
        registered_at: '2026-12-01T10:00:00Z',
        install: '00000000-0000-0000-0000-0000000000c1',
      },
      [`GET /api/v1/servers/${SID}/commands/00000000-0000-0000-0000-0000000000c1`]: {
        state: 'taken',
        run_id: '2026-12-01T10:00:05Z-ab12',
      },
    })
    await drop(wrapper)
    await wrapper.get('[data-test="save"]').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('[data-test="step-registered"]').text()).toBe(en?.connect.registered)
    expect(wrapper.get('[data-test="step-passport"]').text()).toBe(en?.connect.passport_given)
    expect(wrapper.get('[data-test="install-run"]').attributes('href')).toBe(
      `/servers/${SID}/runs/2026-12-01T10:00:05Z-ab12`,
    )
    wrapper.unmount()
  })

  it('chooses its project on the screen when the fleet opens it (DM-244)', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createPanelRouter(createMemoryHistory())
    await router.push('/servers/new')
    const api = fakeApi({
      'GET /api/v1/projects': [
        { id: 'pa', name: 'Alpha' },
        { id: 'pb', name: 'Beta' },
      ],
      [CHECK]: GOOD,
      'POST /api/v1/projects/pb/servers/check': GOOD,
    })
    const { useMeStore } = await import('../stores/me')
    useMeStore().me = {
      user: { id: 'u', telegram_id: 1, first_name: 'U', username: null },
      is_superadmin: true,
      projects: [],
      panel_grants: [],
    }
    const wrapper = mount(AddServerView, {
      global: {
        plugins: [pinia, router, createPanelI18n()],
        provide: {
          [API_CLIENT as symbol]: api.client,
          [RUNTIME_CONFIG as symbol]: {
            apiOrigin: 'https://api.example.com',
          },
        },
      },
    })
    await flushPromises()
    await wrapper.vm.$nextTick()
    // the superadmin: every project; a file before a project -- not checked
    await drop(wrapper)
    expect(api.asked.filter((a) => a.method === 'POST')).toHaveLength(0)
    expect(wrapper.find('[data-test="pick-first"]').exists()).toBe(true)
    await wrapper.get('[data-test="project"]').setValue('pb')
    await flushPromises()
    expect(api.asked.filter((a) => a.method === 'POST').map((a) => a.path)).toEqual([
      '/api/v1/projects/pb/servers/check',
    ])
    wrapper.unmount()
  })

  it('installs with the restore of a backup of the project, chosen (DM-228)', async () => {
    const { wrapper, asked } = await view({
      [CHECK]: GOOD,
      [CREATE]: MADE,
      ['GET /api/v1/projects/pa/backups']: {
        store: true,
        own: [],
        others: [{ id: 'b9', made_at: '2026-12-08T03:00:00Z', server: 'alpha-prod' }],
      },
      [`GET /api/v1/servers/${SID}/connect`]: { ...MADE, command: null },
    })
    await drop(wrapper)
    await flushPromises()
    await wrapper.get('[data-test="restore-with-check"]').setValue(true)
    const save = () => wrapper.get('[data-test="save"]').element as HTMLButtonElement
    expect(save().disabled).toBe(true) // the backup not chosen yet
    await wrapper.get('[data-test="restore-with-pick"]').setValue('b9')
    expect(save().disabled).toBe(false)
    await wrapper.get('[data-test="save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)[1]).toEqual({
      passport: PASSPORT,
      secrets: {},
      restore: 'b9',
    })
    wrapper.unmount()
  })
})

// DM-317: a server that runs already -- no file; a token of the project and
// one command whose box sends the passport it runs on; nothing installed.
describe('a server that runs already', () => {
  const RUNNING = 'POST /api/v1/projects/pa/servers/running'
  const TID = '00000000-0000-0000-0000-0000000000d1'
  const LINE = ` T=${TOKEN}; printf 'X-Primer-Token: %s...' "$T" | curl ... bash install.sh`
  const CONNECTED = {
    ...MADE,
    command: null,
    state: 'registered',
    registered_at: '2026-12-15T10:00:00Z',
    install: null,
    running: true,
  }

  it('gives the command, waits for the passport, then the box: nothing installed', async () => {
    vi.useFakeTimers()
    try {
      let polls = 0
      const { wrapper, asked } = await view({
        [RUNNING]: {
          token: TID,
          command: LINE,
          expires_at: '2099-01-01T00:00:00Z',
          connection: null,
        },
        [`GET /api/v1/projects/pa/servers/running/${TID}`]: () => {
          polls += 1
          const connection = polls < 2 ? null : CONNECTED
          return new Response(
            JSON.stringify({
              token: TID,
              command: null,
              expires_at: '2099-01-01T00:00:00Z',
              connection,
            }),
            { status: 200 },
          )
        },
        [`GET /api/v1/servers/${SID}/connect`]: CONNECTED,
      })
      expect(wrapper.find('[data-test="drop"]').exists()).toBe(true)
      await wrapper.get('[data-test="mode-running"]').trigger('click')
      expect(wrapper.find('[data-test="drop"]').exists()).toBe(false)
      expect(wrapper.find('[data-test="running-command"]').exists()).toBe(false)
      await wrapper.get('[data-test="running-take"]').trigger('click')
      await flushPromises()
      expect(wrapper.get('[data-test="running-command"]').element.textContent).toBe(LINE)
      expect(wrapper.find('[data-test="running-waiting"]').exists()).toBe(true)
      await vi.advanceTimersByTimeAsync(3000)
      expect(wrapper.find('[data-test="running-waiting"]').exists()).toBe(true)
      await vi.advanceTimersByTimeAsync(3000)
      await flushPromises()
      expect(wrapper.get('[data-test="step-registered"]').text()).toBe(en?.connect.registered)
      expect(wrapper.get('[data-test="step-running"]').text()).toBe(en?.connect.running_registered)
      expect(wrapper.find('[data-test="step-passport-wait"]').exists()).toBe(false)
      expect(wrapper.find('[data-test="step-install"]').exists()).toBe(false)
      // the box registered and nothing is installed: no more asking
      const before = asked.length
      await vi.advanceTimersByTimeAsync(30000)
      expect(asked.length).toBe(before)
      expect(asked.filter((a) => a.method === 'POST').map((a) => a.path)).toEqual([
        '/api/v1/projects/pa/servers/running',
      ])
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })
})

// DM-235: a key typed for a new server, or taken with "Use", keeps its lines.
describe('DM-235', () => {
  const KEY_TEXT =
    '-----BEGIN OPENSSH PRIVATE KEY-----\nbWFkZS11cC1rZXk=\n-----END OPENSSH PRIVATE KEY-----\n'

  it('test_probe_DM_235_every_place_keeps_the_lines_of_a_new_server', async () => {
    const { wrapper, asked } = await view({
      [CHECK]: { ...GOOD, secrets: ['comms.TELEGRAM_BOT_TOKEN', 'comms.ZOOM_SECRET'] },
      'GET /api/v1/projects/pa/secrets': [
        {
          path: 'comms.ZOOM_SECRET',
          value: KEY_TEXT,
          server: 'z-test',
          role: 'test',
          deleted: false,
        },
      ],
      [CREATE]: MADE,
      [`GET /api/v1/servers/${SID}/connect`]: { ...MADE, command: null },
    })
    await drop(wrapper)
    await wrapper.get('[data-test="ask-comms.TELEGRAM_BOT_TOKEN"] textarea').setValue(KEY_TEXT)
    await wrapper.get('[data-test="use-comms.ZOOM_SECRET"]').trigger('click')
    const used = wrapper.get('[data-test="ask-comms.ZOOM_SECRET"] textarea')
    expect((used.element as HTMLTextAreaElement).value).toBe(KEY_TEXT)
    await wrapper.get('[data-test="save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)[1]).toEqual({
      passport: PASSPORT,
      secrets: { 'comms.TELEGRAM_BOT_TOKEN': KEY_TEXT, 'comms.ZOOM_SECRET': KEY_TEXT },
    })
    wrapper.unmount()
  })
})
