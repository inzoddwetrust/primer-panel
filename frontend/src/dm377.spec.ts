import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import ConnectBox from './components/ConnectBox.vue'
import InsideBox from './components/InsideBox.vue'
import KeyWaitNote from './components/KeyWait.vue'
import RunView from './views/RunView.vue'
import { API_CLIENT } from './api/client'
import { RUNTIME_CONFIG } from './config-key'
import { createPanelI18n } from './i18n'
import { createPanelRouter } from './router'
import { STREAM, type KeyWait, type RunPage } from './run'
import { known } from './servers.fixtures'
import { fakeApi, type Answer } from './testing'
import { BUILT_IN } from './texts'

// DM-377 (the owner's word 23.12): the site leads the person. The connection
// goes to the installation's run by itself; a key to add is brought to the
// eyes, its "Copy the key" focused; "Check the key" is asked at once and its
// answer said; a part the server does not need is not there.

const en = BUILT_IN.en
const SID = '00000000-0000-0000-0000-0000000000b1'
const CID = '00000000-0000-0000-0000-0000000000c1'
const RUN = '2026-12-23T12:00:00Z-ab12'
const COMMANDS = `POST /api/v1/servers/${SID}/commands`
const PAGE = `GET /api/v1/servers/${SID}/runs/${RUN}`

class FakeStream {
  closed = false
  private heard = new Map<string, ((event: MessageEvent<string>) => void)[]>()
  constructor(readonly url: string) {}
  addEventListener(name: string, listener: (event: MessageEvent<string>) => void): void {
    this.heard.set(name, [...(this.heard.get(name) ?? []), listener])
  }
  close(): void {
    this.closed = true
  }
  send(name: string, data: unknown): void {
    for (const listener of this.heard.get(name) ?? []) {
      listener({ data: JSON.stringify(data) } as MessageEvent<string>)
    }
  }
}

const mounted: VueWrapper[] = []
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
  vi.useRealTimers()
})

async function shown(component: object, props: Record<string, unknown>, answers = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createPanelRouter(createMemoryHistory())
  await router.push('/projects')
  const api = fakeApi(answers as Record<string, Answer>)
  const streams: FakeStream[] = []
  const wrapper = mount(component, {
    props,
    attachTo: document.body, // the focus is of a page
    global: {
      plugins: [pinia, router, createPanelI18n()],
      provide: {
        [API_CLIENT as symbol]: api.client,
        [RUNTIME_CONFIG as symbol]: { apiOrigin: 'https://api.example.com' },
        [STREAM as symbol]: (url: string) => {
          const stream = new FakeStream(url)
          streams.push(stream)
          return stream
        },
      },
    },
  })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router, streams, asked: api.asked }
}

const focused = () => document.activeElement?.getAttribute('data-test')

const WAIT: KeyWait = {
  run_id: RUN,
  repo: 'git@github.com:o/alpha.git',
  key: 'ssh-ed25519 AAAA alpha-prod 203.0.113.7',
  page: 'https://github.com/o/alpha/settings/keys',
  write: false,
  why: null,
  wait_s: null, // the machine v0.1.34: no term
  again: false,
  at: '2026-12-23T12:00:03.000Z',
  state: 'waiting',
  reason: null,
  attempt: null,
}
const look = (attempt: number, result: 'access' | 'refused', answer: string | null = null) => ({
  ...WAIT,
  attempt: { at: '2026-12-23T12:01:00.000Z', attempt, result, answer, next_s: null, left_s: null },
})

function run(extra: Partial<RunPage> = {}): RunPage {
  return {
    run_id: RUN,
    server_name: 'alpha-prod',
    verb: 'install',
    started_at: '2026-12-23T12:00:00Z',
    ended_at: null,
    outcome: null,
    status: 'running',
    verdict: null,
    report_llm: null,
    repeat: null,
    last_seq: 0,
    key_wait: null,
    started_by: { kind: 'person', user_id: 'u1', name: 'Bo', via: 'panel' },
    machine_update: null,
    can_stop: true,
    can_key_look: true,
    can_key_check: false,
    ...extra,
  }
}

const page = (extra: Partial<RunPage> = {}, answers = {}) =>
  shown(RunView, { serverId: SID, runId: RUN }, { [PAGE]: run(extra), ...answers })

describe('the connection leads to the installation', () => {
  const CONNECT = `GET /api/v1/servers/${SID}/connect`
  const COMMAND = `GET /api/v1/servers/${SID}/commands/${CID}`
  const made = {
    server: { id: SID, name: 'alpha-prod', role: 'prod' },
    state: 'registered',
    command: null,
    expires_at: null,
    registered_at: '2026-12-23T12:00:00Z',
    install: CID,
  }

  it('test_probe_DM_377_connect_goes_to_the_install', async () => {
    vi.useFakeTimers()
    let run_id: string | null = null
    const { router } = await shown(
      ConnectBox,
      { serverId: SID },
      {
        [CONNECT]: made,
        [COMMAND]: () => new Response(JSON.stringify({ state: 'taken', run_id })),
      },
    )
    // taken, no run of it yet: the page stays
    expect(router.currentRoute.value.name).toBe('projects')
    run_id = RUN
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('run')
    expect(router.currentRoute.value.params).toEqual({ serverId: SID, runId: RUN })
  })

  it('an installation that never began leads to its command, which says why', async () => {
    for (const state of ['refused', 'expired']) {
      const { router } = await shown(
        ConnectBox,
        { serverId: SID },
        { [CONNECT]: made, [COMMAND]: { state, run_id: null } },
      )
      expect(router.currentRoute.value.name, state).toBe('command')
    }
    // the pair: a box not registered yet leads nowhere
    const waiting = await shown(
      ConnectBox,
      { serverId: SID },
      { [CONNECT]: { ...made, state: 'waiting', install: null } },
    )
    expect(waiting.router.currentRoute.value.name).toBe('projects')
  })
})

describe('the run brings what needs the person to their eyes', () => {
  it('test_probe_DM_377_the_key_takes_the_focus', async () => {
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView')
    const { wrapper, streams } = await page()
    expect(focused()).not.toBe('key-copy')
    streams[0]?.send('key', WAIT)
    await flushPromises()
    expect(wrapper.get('[data-test="key-hint"]').text()).toBe(en?.key.hint_read)
    expect(focused()).toBe('key-copy')
    expect(scrolled).toHaveBeenCalled()
    // the next repository's key: the focus again
    ;(document.activeElement as HTMLElement).blur()
    streams[0]?.send('key', { ...WAIT, repo: 'git@github.com:o/b.git', at: 'later' })
    await flushPromises()
    expect(focused()).toBe('key-copy')
    // the pair: a server's card shows the wait and takes no focus
    ;(document.activeElement as HTMLElement).blur()
    const card = await shown(KeyWaitNote, { wait: WAIT, serverId: SID })
    expect(card.wrapper.find('[data-test="key-check"]').exists()).toBe(false)
    expect(focused()).not.toBe('key-copy')
    scrolled.mockRestore()
  })

  it('a run that ends red says why, focused; a green one takes no focus', async () => {
    const steps = [
      {
        phase: 'main',
        stack: 'pridem-host',
        name: 'preflight',
        status: 'failed',
        reason: { code: 'preflight:os' },
        verify: null,
      },
    ]
    for (const result of ['red', 'green']) {
      let over = false
      const verdict = { result, exit_code: 1, finished: '2026-12-23T12:05:00Z', verified: true }
      const findings = { steps, doctor_diff: null, incomplete: [], acted: ['preflight'] }
      const { streams, wrapper } = await page(
        {},
        {
          [PAGE]: () =>
            new Response(
              JSON.stringify(over ? run({ status: 'finished', verdict, findings }) : run()),
            ),
        },
      )
      over = true
      streams[0]?.send('status', { status: 'finished' })
      await flushPromises()
      if (result === 'red') expect(['outcome', 'summary']).toContain(focused())
      else expect(['outcome', 'summary']).not.toContain(focused())
      wrapper.unmount()
      mounted.pop()
    }
  })
})

describe('"Check the key"', () => {
  it('test_probe_DM_377_check_the_key_answers_at_once', async () => {
    const posted: unknown[] = []
    const { wrapper, streams } = await page(
      { key_wait: WAIT },
      {
        [COMMANDS]: (body: unknown) => {
          posted.push(body)
          return new Response(JSON.stringify({ id: CID }), { status: 201 })
        },
      },
    )
    const button = () => wrapper.get('[data-test="key-check"]')
    expect(button().text()).toBe(en?.key.check)
    expect(wrapper.find('[data-test="key-attempt"]').exists()).toBe(false)
    await button().trigger('click')
    await flushPromises()
    expect(posted).toEqual([{ verb: 'key-look', args: { run_id: RUN }, confirmed: true }])
    expect(button().text()).toBe(en?.key.checking) // until the box answers
    streams[0]?.send('key', look(1, 'refused', 'Permission denied (publickey).'))
    await flushPromises()
    await new Promise((done) => setTimeout(done, 1))
    const said = wrapper.get('[data-test="key-attempt"]').text()
    expect(said).toContain('does not work yet')
    expect(said).toContain('Permission denied (publickey).')
    // the key and the buttons stay; the button is ready to be pressed again
    expect(wrapper.get('[data-test="key-key"]').text()).toBe(WAIT.key)
    expect(wrapper.find('[data-test="key-page"]').exists()).toBe(true)
    expect(button().attributes('disabled')).toBeUndefined()
    expect(focused()).toBe('key-check')
    await button().trigger('click')
    await flushPromises()
    expect(posted).toHaveLength(2)
    streams[0]?.send('key', { ...look(2, 'access'), state: 'granted' })
    await flushPromises()
    expect(wrapper.find('[data-test="key-check"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="key-title"]').text()).toBe(en?.key.state.granted)
  })

  it('test_probe_DM_377_a_press_nobody_waits_for_is_said', async () => {
    vi.useFakeTimers()
    const refused = {
      state: 'refused',
      refusal: 'refused-before-run',
      refusal_reason: { refused: 'key-not-waiting', params: { run_id: RUN } },
    }
    let answer: unknown = { state: 'taken', refusal: null }
    const { wrapper, asked, streams } = await page(
      { key_wait: WAIT },
      {
        [COMMANDS]: () => new Response(JSON.stringify({ id: CID }), { status: 201 }),
        [`GET /api/v1/servers/${SID}/commands/${CID}`]: () => new Response(JSON.stringify(answer)),
      },
    )
    const button = () => wrapper.get('[data-test="key-check"]')
    await button().trigger('click')
    await vi.advanceTimersByTimeAsync(1100)
    expect(button().attributes('disabled')).toBeDefined() // taken: no answer yet
    answer = refused
    await vi.advanceTimersByTimeAsync(1100)
    expect(wrapper.get('[data-test="key-unheard"]').text()).toBe(
      `key-look: ${RUN} waits for no key now`,
    )
    expect(button().attributes('disabled')).toBeUndefined()
    expect(focused()).toBe('key-check')
    // answered: the command is asked after no more
    const before = asked.length
    await vi.advanceTimersByTimeAsync(3000)
    expect(asked).toHaveLength(before)
    // the pair: the run's own answer comes first -- no word of a refusal
    answer = { state: 'taken', refusal: null }
    await button().trigger('click')
    await vi.advanceTimersByTimeAsync(10)
    expect(wrapper.find('[data-test="key-unheard"]').exists()).toBe(false)
    streams[0]?.send('key', look(1, 'refused', 'denied'))
    await vi.advanceTimersByTimeAsync(10)
    expect(wrapper.find('[data-test="key-unheard"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="key-attempt"]').text()).toContain('denied')
  })

  it('a refusal of the Panel is said, no answer frees the button', async () => {
    const refused = await page(
      { key_wait: WAIT },
      {
        [COMMANDS]: () =>
          new Response('{"error":{"class":"conflict","message":"no"}}', { status: 409 }),
      },
    )
    await refused.wrapper.get('[data-test="key-check"]').trigger('click')
    await flushPromises()
    expect(refused.wrapper.get('[data-test="key-check"]').attributes('data-flash')).toBe('err')
    vi.useFakeTimers()
    const silent = await page(
      { key_wait: WAIT },
      { [COMMANDS]: () => new Response(JSON.stringify({ id: CID }), { status: 201 }) },
    )
    await silent.wrapper.get('[data-test="key-check"]').trigger('click')
    await vi.advanceTimersByTimeAsync(14000)
    expect(silent.wrapper.get('[data-test="key-check"]').attributes('disabled')).toBeDefined()
    await vi.advanceTimersByTimeAsync(1500)
    expect(silent.wrapper.get('[data-test="key-unheard"]').text()).toBe(en?.key.unanswered)
    expect(silent.wrapper.get('[data-test="key-check"]').attributes('disabled')).toBeUndefined()
  })

  it('is of a run that waits for a press, and of who may press', async () => {
    const none = [
      { can_key_look: false, key_wait: WAIT },
      // a machine before DM-309 looks by itself
      { key_wait: { ...WAIT, wait_s: 1800 } },
      { key_wait: { ...WAIT, state: 'granted' as const } },
    ]
    for (const extra of none) {
      const { wrapper } = await page(extra)
      expect(wrapper.find('[data-test="key-check"]').exists()).toBe(false)
    }
  })

  it('a run over without access: the same words, the run again (DM-312)', async () => {
    const over = { status: 'finished' as const, can_key_look: false, can_key_check: true }
    const red = { ...WAIT, state: 'not_granted' as const, reason: 'deploy_key:no-access' }
    const { wrapper } = await page({ ...over, key_wait: red })
    expect(wrapper.get('[data-test="key-added-go"]').text()).toBe(en?.key.check)
    // the pair: a run stopped while it waited is no run without access
    const stopped = await page({ ...over, key_wait: { ...red, reason: 'interrupted' } })
    expect(stopped.wrapper.find('[data-test="key-added"]').exists()).toBe(false)
  })
})

describe('a part the server does not need', () => {
  const inside = (parts: { part: string; state: string }[]) => {
    const all = known()
    all.server = { ...all.server, machine_parts: parts } as typeof all.server
    return shown(InsideBox, { known: all })
  }

  it('test_probe_DM_377_no_row_no_ill', async () => {
    const well = [
      { part: 'agent', state: 'active' },
      { part: 'edge', state: 'running' },
    ]
    // the machine names no egress on a server that needs none: no row, not ill
    const { wrapper } = await inside(well)
    expect(wrapper.find('[data-test="row-edge"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="row-egress"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="state-server"]').text()).toContain(en?.inside.all_working)
    // the pair: needed and missing -- red, as it was
    const missing = await inside([...well, { part: 'egress', state: 'absent' }])
    expect(missing.wrapper.get('[data-test="row-egress"] .dt').classes()).toContain('bad')
    expect(missing.wrapper.get('[data-test="state-server"]').classes()).toContain('bad')
  })
})
