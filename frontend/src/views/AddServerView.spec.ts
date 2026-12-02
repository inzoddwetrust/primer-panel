import { BUILT_IN } from '../texts'
import { describe, expect, it } from 'vitest'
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
  ' curl -fsSLO https://github.com/inzoddwetrust/primer/releases/download/v0.1.16/install.sh' +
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
      plugins: [pinia, router, createPanelI18n('en')],
      provide: {
        [API_CLIENT as symbol]: api.client,
        [RUNTIME_CONFIG as symbol]: {
          apiOrigin: 'https://api.example.com',
          languages: ['en'],
          defaultLanguage: 'en',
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
    expect(command).toContain('/releases/download/v0.1.16/install.sh')
    wrapper.unmount()
  })

  it('checks the dropped passport and says the server it makes', async () => {
    const { wrapper, asked } = await view({ [CHECK]: GOOD })
    await drop(wrapper)
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { passport: PASSPORT },
    ])
    expect(wrapper.get('[data-test="good-name"]').text()).toBe('alpha-test-1 · test')
    expect(wrapper.get('[data-test="good-facts"]').text()).toBe(
      'test.alpha.example · api-test.alpha.example · brand look',
    )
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
    expect(wrapper.find('[data-test="drop"]').exists()).toBe(true)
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
    const field = (path: string) => wrapper.get(`[data-test="ask-${path}"] input`)
    expect(field('comms.TELEGRAM_BOT_TOKEN').attributes('type')).toBe('password')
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
})
