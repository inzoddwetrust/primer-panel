import { BUILT_IN } from '../texts'
import { CODES } from '../codes'
import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import RunView from './RunView.vue'
import { API_CLIENT } from '../api/client'
import { RUNTIME_CONFIG } from '../config-key'
import { createPanelI18n } from '../i18n'
import { createPanelRouter } from '../router'
import { STREAM, type RunPage } from '../run'
import { useMeStore } from '../stores/me'
import { fakeApi, type Answer } from '../testing'

// A stand-in of EventSource: the test sends its events by hand.
class FakeStream {
  listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>()
  closed = false
  url: string
  constructor(url: string) {
    this.url = url
  }
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener])
  }
  close(): void {
    this.closed = true
  }
  send(type: string, data: unknown): void {
    for (const listener of this.listeners.get(type) ?? []) {
      listener(new MessageEvent(type, { data: JSON.stringify(data) }))
    }
  }
}

function runPage(extra: Partial<RunPage> = {}): RunPage {
  return {
    run_id: 'r1',
    server_name: 'alpha-test',
    verb: 'update',
    started_at: '2026-11-24T12:00:00Z',
    ended_at: null,
    outcome: null,
    status: 'running',
    verdict: null,
    report_llm: null,
    repeat: null,
    last_seq: 0,
    key_wait: null,
    // DM-221: who started it, a machine update's versions
    started_by: { kind: 'panel' },
    machine_update: null,
    ...extra,
  }
}

async function view(answers: Record<string, Answer>) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createPanelRouter(createMemoryHistory())
  await router.push('/projects')
  const api = fakeApi(answers)
  const streams: FakeStream[] = []
  const wrapper = mount(RunView, {
    props: { serverId: 's1', runId: 'r1' },
    global: {
      plugins: [pinia, router, createPanelI18n()],
      provide: {
        [API_CLIENT as symbol]: api.client,
        [RUNTIME_CONFIG as symbol]: {
          apiOrigin: 'https://api.example.com',
        },
        [STREAM as symbol]: (url: string) => {
          const stream = new FakeStream(url)
          streams.push(stream)
          return stream
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, asked: api.asked, streams }
}

const PAGE = 'GET /api/v1/servers/s1/runs/r1'

function step(event: string, seq: number, extra: Record<string, unknown> = {}) {
  return {
    event,
    seq,
    at: `2026-11-24T12:00:0${seq}.000Z`,
    phase: 'main',
    stack: 'alpha',
    name: 'build',
    order: 1,
    ...extra,
  }
}

describe('a run', () => {
  it('says each step by its phrase, its code only under the details (DM-221)', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    streams[0]?.send('line', step('step_started', 2))
    streams[0]?.send('line', step('step_finished', 3, { status: 'ok', duration_s: 41 }))
    await flushPromises()
    const row = wrapper.get('[data-step="build"]')
    // changed by DM-241: the words of a step are the machine's title
    expect(row.get('.n').text()).toBe(CODES['en']?.['step:build'])
    expect(row.text()).not.toContain('build ')
    expect(wrapper.get('[data-test="technical"] [data-test="step-build"]').text()).toContain('ok')
  })

  it('opens the facts of a step on a press, and closes them (DM-246)', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    streams[0]?.send('line', step('step_started', 2))
    streams[0]?.send(
      'line',
      step('step_finished', 3, { status: 'ok', duration_s: 41, verify: { image: 'app:97634c4' } }),
    )
    await flushPromises()
    expect(wrapper.find('[data-test="facts-build"]').exists()).toBe(false)
    await wrapper.get('[data-step="build"]').trigger('click')
    const facts = wrapper.get('[data-test="facts-build"]').text()
    expect(facts).toContain('alpha')
    expect(facts).toContain('image')
    expect(facts).toContain('app:97634c4')
    await wrapper.get('[data-step="build"]').trigger('click')
    expect(wrapper.find('[data-test="facts-build"]').exists()).toBe(false)
  })

  it('test_probe_DM_156_ladder_live', async () => {
    // Changed by DM-229, by the dispatcher's word: names of the data are neutral.
    // A step appears with its step_started and changes with its
    // step_finished -- as the events come, before the run ends.
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    const [stream] = streams
    expect(stream?.url).toBe('https://api.example.com/api/v1/streams/servers/s1/runs/r1')
    expect(wrapper.find('[data-test="step-build"]').exists()).toBe(false)
    stream?.send('line', step('step_started', 2))
    await flushPromises()
    expect(wrapper.get('[data-test="step-build"] [data-test="step-status"]').text()).toBe('running')
    stream?.send('line', step('step_finished', 3, { status: 'ok', duration_s: 1.5 }))
    await flushPromises()
    expect(wrapper.get('[data-test="step-build"] [data-test="step-status"]').text()).toBe('ok')
    expect(wrapper.get('[data-test="status"]').text()).toBe('running')
  })

  it('shows the log as it came, nothing added', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    const line = {
      event: 'log',
      seq: 2,
      at: '2026-11-24T12:00:02.000Z',
      phase: 'main',
      stack: 'alpha',
      name: 'build',
      stream: 'stderr',
      line: '  token=s3cr3t-marker <b>raw</b>  ',
    }
    streams[0]?.send('line', line)
    await flushPromises()
    expect(wrapper.get('[data-test="log"]').text()).toContain(
      'alpha/build   token=s3cr3t-marker <b>raw</b>',
    )
    expect(wrapper.find('[data-test="log"] b').exists()).toBe(false)
  })

  it('shows the last lines of a long log, and all of them when asked', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    for (let seq = 1; seq <= 1002; seq++) {
      streams[0]?.send('line', {
        event: 'log',
        seq,
        at: 'a',
        stack: 's',
        name: 'n',
        stream: 'stdout',
        line: `L${seq}`,
      })
    }
    await flushPromises()
    const shown = () =>
      wrapper
        .get('[data-test="log"]')
        .text()
        .split('\n')
        .map((row) => row.trim())
        .filter((row) => row !== '')
    // changed by the owner's word 22.12: the newest line is the first on the
    // page; the copy of the journal is in the order the lines came
    expect(shown().length).toBe(1000)
    expect(shown()[0]).toBe('a s/n L1002')
    expect(shown().at(-1)).toBe('a s/n L3')
    const copied = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve())
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: copied },
      configurable: true,
    })
    await wrapper.get('[data-test="copy-log"]').trigger('click')
    const text = String(copied.mock.calls[0]?.[0]).trim().split('\n')
    expect(text[0]).toBe('a s/n L3')
    expect(text.at(-1)).toBe('a s/n L1002')
    await wrapper.get('[data-test="show-all"]').trigger('click')
    expect(shown().length).toBe(1002)
    expect(shown().at(-1)).toBe('a s/n L1')
  })

  it('tells an abandoned run from a finished one, and closes the stream', async () => {
    let page = runPage()
    const { wrapper, streams } = await view({ [PAGE]: () => new Response(JSON.stringify(page)) })
    page = runPage({ status: 'abandoned' })
    streams[0]?.send('status', { status: 'abandoned', last_seq: 4 })
    await flushPromises()
    expect(wrapper.get('[data-test="status"]').text()).toBe(
      'stopped with no result: the server ended it without saying how it went',
    )
    expect(streams[0]?.closed).toBe(true)
  })

  it('copies the report for an LLM byte for byte', async () => {
    const report = '  # Report\n\nsecret-looking: s3cr3t-marker  \n'
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
    const { wrapper } = await view({
      [PAGE]: runPage({
        status: 'finished',
        report_llm: report,
        verdict: { result: 'green', exit_code: 0, finished: 'f', verified: false },
      }),
    })
    await wrapper.get('[data-test="copy"]').trigger('click')
    expect(writeText).toHaveBeenCalledWith(report)
    expect(wrapper.get('[data-test="verdict"]').text()).toContain('signature does not hold')
  })

  it('repeats the same command through its window; a destructive one by the tick', async () => {
    // Changed by DM-229: "repeat" opens the window of an action; what it
    // queues goes confirmed, and a destructive one waits for the tick -- the
    // Panel puts the server's name (R-18 cancelled by the owner).
    const plain = await view({
      [PAGE]: runPage({
        repeat: { verb: 'update', args: { tries: ['shop=1.2.3'] }, sure: false, name: false },
      }),
      'POST /api/v1/servers/s1/commands': { id: 'c1' },
    })
    await plain.wrapper.get('[data-test="repeat"]').trigger('click')
    expect(plain.asked.some((a) => a.method === 'POST')).toBe(false)
    expect(plain.wrapper.find('[data-test="understand"]').exists()).toBe(false)
    await plain.wrapper.get('[data-test="dialog-confirm"]').trigger('click')
    await flushPromises()
    expect(plain.asked.find((a) => a.method === 'POST')?.body).toEqual({
      verb: 'update',
      args: { tries: ['shop=1.2.3'] },
      confirmed: true,
    })
    const destructive = await view({
      [PAGE]: runPage({ repeat: { verb: 'destroy', args: {}, sure: false, name: true } }),
      'POST /api/v1/servers/s1/commands': { id: 'c2' },
    })
    await destructive.wrapper.get('[data-test="repeat"]').trigger('click')
    const confirm = destructive.wrapper.get('[data-test="dialog-confirm"]')
    expect((confirm.element as HTMLButtonElement).disabled).toBe(true)
    await destructive.wrapper.get('[data-test="understand"] input').setValue(true)
    await confirm.trigger('click')
    await flushPromises()
    expect(destructive.asked.find((a) => a.method === 'POST')?.body).toEqual({
      verb: 'destroy',
      args: { confirm: 'alpha-test' },
      confirmed: true,
    })
  })

  it('says where to repeat when the run cannot be; a run not seen is not found', async () => {
    const { wrapper } = await view({ [PAGE]: runPage() })
    expect(wrapper.find('[data-test="repeat"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="no-repeat"]').exists()).toBe(true)
    const missing = await view({})
    expect(missing.wrapper.find('[data-test="not-found"]').exists()).toBe(true)
    expect(missing.streams).toEqual([])
  })
})

describe('a run waiting for a key (DM-159)', () => {
  const wait = {
    run_id: 'r1',
    repo: 'git@github.com:o/alpha.git',
    key: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl pridem x',
    page: 'https://github.com/o/alpha/settings/keys',
    write: false,
    why: null,
    wait_s: 1800,
    again: false,
    at: '2026-11-26T12:00:03.000Z',
    state: 'waiting' as const,
    reason: null,
  }

  it('shows the wait the page reads, and the stream changes it', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage({ key_wait: wait }) })
    expect(wrapper.get('[data-test="key-key"]').text()).toBe(wait.key)
    streams[0]!.send('key', { ...wait, state: 'granted' })
    await flushPromises()
    expect(wrapper.get('[data-test="key-wait"] h2').text()).toContain('went on')
  })

  it('shows a wait that comes by the stream', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    expect(wrapper.find('[data-test="key-wait"]').exists()).toBe(false)
    streams[0]!.send('key', wait)
    await flushPromises()
    expect(wrapper.get('[data-test="key-page"]').attributes('href')).toBe(wait.page)
  })

  it('a machine update to the version it had: "was already" (DM-221 fix 2)', async () => {
    const { wrapper } = await view({
      [PAGE]: runPage({
        verb: 'self-update',
        status: 'finished',
        verdict: {
          result: 'green',
          exit_code: 0,
          finished: '2026-11-24T12:01:00Z',
          verified: true,
        },
        machine_update: { from: '0.1.13', to: '0.1.13', run_id: 'r1' },
      }),
    })
    expect(wrapper.get('[data-test="summary"]').text()).toContain(
      'The machine was already on 0.1.13',
    )
    expect(wrapper.get('[data-test="summary"]').text()).not.toContain('→')
  })

  it('a length to the hundredth; a line of stderr is not red (DM-221 fix 2)', async () => {
    const { wrapper, streams } = await view({ [PAGE]: runPage() })
    streams[0]?.send('line', step('step_started', 2))
    streams[0]?.send(
      'line',
      step('step_finished', 3, { status: 'ok', duration_s: 1.2345678901234567 }),
    )
    streams[0]?.send('line', {
      event: 'log',
      seq: 4,
      at: '2026-11-24T12:00:02.000Z',
      phase: 'main',
      stack: 'ssl',
      name: 'ssl_renew',
      stream: 'stderr',
      line: 'Saving debug log to /var/log/letsencrypt/letsencrypt.log',
    })
    await flushPromises()
    const technical = wrapper.get('[data-test="technical"] [data-test="step-build"]').text()
    expect(technical).toContain('1.23 s')
    expect(technical).not.toContain('1.2345')
    expect(wrapper.findAll('[data-test="log"] span.stderr')).toHaveLength(0)
    expect(wrapper.get('[data-test="log"]').html()).not.toContain('class="stderr"')
  })
})

describe('a run says the truth by its facts (DM-229)', () => {
  const finished = (extra: Partial<RunPage>) =>
    runPage({
      status: 'finished',
      ended_at: '2026-11-24T12:01:00Z',
      verdict: { result: 'incomplete', exit_code: 0, finished: 'x', verified: true },
      ...extra,
    })

  it('says a check found the server behind its branch, its steps in the ladder', async () => {
    const { wrapper } = await view({
      [PAGE]: finished({
        verb: 'doctor',
        report_llm: 'report',
        findings: {
          steps: [],
          doctor_diff: [
            { stack: 'shop', name: 'fetch_root', code: 'fetch_root:fetch', ref: 'dev' },
          ],
          incomplete: [],
        },
      }),
      'GET /api/v1/servers/s1': { project: { name: 'Alpha' } },
    })
    expect(wrapper.get('[data-test="outcome-title"]').text()).toBe(
      BUILT_IN.en?.outcome.doctor_behind.title,
    )
    expect(wrapper.get('[data-test="outcome-text"]').text()).toContain('dev')
    expect(wrapper.get('[data-test="outcome-text"]').text()).toContain('Alpha')
    expect(wrapper.get('[data-test="outcome-link"]').attributes('href')).toBe('/servers/s1')
    const checks = wrapper.findAll('[data-test="check"]')
    expect(checks.map((c) => c.attributes('data-step'))).toEqual(['fetch_root'])
    expect(wrapper.text()).not.toContain(BUILT_IN.en?.run.no_steps)
    expect(wrapper.get('[data-test="check-code"]').text()).toContain('fetch_root:fetch')
  })

  it('says the warnings of the verdict under its outcome; none -- no block (DM-291)', async () => {
    const warning = {
      stack: 'dep-a',
      name: 'seams_check',
      code: 'seams_check:package-missing',
      slot: 'skin',
      dependency: 'dep-a',
    }
    const { wrapper } = await view({
      [PAGE]: finished({
        verb: 'update',
        verdict: { result: 'green', exit_code: 0, finished: 'x', verified: true },
        findings: { steps: [], doctor_diff: null, incomplete: [], warnings: [warning] },
      }),
    })
    const items = wrapper.findAll('[data-test="warning"]').map((w) => w.text())
    expect(items).toEqual([
      'skin: the passport gives no package for dep-a, which the box installs · package skin',
    ])
    const plain = await view({
      [PAGE]: finished({
        verb: 'update',
        verdict: { result: 'green', exit_code: 0, finished: 'x', verified: true },
        findings: { steps: [], doctor_diff: null, incomplete: [] },
      }),
    })
    expect(plain.wrapper.find('[data-test="warnings"]').exists()).toBe(false)
  })

  it('says a clean check so, not "no steps yet"', async () => {
    const { wrapper } = await view({
      [PAGE]: finished({
        verb: 'doctor',
        verdict: { result: 'green', exit_code: 0, finished: 'x', verified: true },
        findings: { steps: [], doctor_diff: [], incomplete: [] },
      }),
    })
    expect(wrapper.get('[data-test="checks-clean"]').text()).toBe(BUILT_IN.en?.outcome.doctor_all)
    expect(wrapper.get('[data-test="outcome-title"]').text()).toBe(
      BUILT_IN.en?.outcome.doctor_clean.title,
    )
  })

  it('shows the facts in the details and in the report it copies', async () => {
    const writeText = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const { wrapper } = await view({
      [PAGE]: finished({
        verb: 'backup',
        verdict: { result: 'green', exit_code: 0, finished: 'x', verified: true },
        report_llm: 'the box report',
        findings: {
          steps: [
            {
              phase: 'data',
              stack: 'shop',
              name: 'backup_scope',
              status: 'ok',
              reason: null,
              verify: { policy: 'disabled' },
            },
          ],
          doctor_diff: null,
          incomplete: [],
        },
      }),
    })
    expect(wrapper.get('[data-test="outcome-title"]').text()).toBe(
      BUILT_IN.en?.outcome.backup_off.title,
    )
    expect(wrapper.get('[data-test="fact"]').text()).toContain('{"policy":"disabled"}')
    // no line of the journal: the ladder is the verdict's steps, not "no steps yet"
    expect(
      wrapper.findAll('[data-test="fact-step"]').map((s) => s.attributes('data-step')),
    ).toEqual(['backup_scope'])
    expect(wrapper.text()).not.toContain(BUILT_IN.en?.run.no_steps)
    await wrapper.get('[data-test="copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith(
      'the box report\n\n## Facts of the steps\n- data/shop/backup_scope: {"policy":"disabled"}\n',
    )
  })

  it('says where a red run stopped and why, in the person language (DM-238)', async () => {
    const red = runPage({
      status: 'finished',
      ended_at: '2026-11-24T12:01:00Z',
      verb: 'update',
      verdict: { result: 'red', exit_code: 1, finished: 'x', verified: true },
      findings: {
        steps: [
          {
            phase: 'build',
            stack: 'shop',
            name: 'build',
            status: 'failed',
            reason: { code: 'build:no-image', service: 'app', commit: 'abc1234' },
            verify: null,
          },
        ],
        doctor_diff: null,
        incomplete: [],
      },
    })
    const { wrapper } = await view({ [PAGE]: red })
    expect(wrapper.get('[data-test="outcome-title"]').text()).toBe(BUILT_IN.en?.outcome.red.title)
    expect(wrapper.get('[data-test="outcome-text"]').text()).toContain(
      'no image of app at abc1234 after the build',
    )
    expect(wrapper.get('[data-test="outcome"]').classes()).toContain('bad')
  })

  it('says each finding of a check with its stack and what differs (DM-238)', async () => {
    const { wrapper } = await view({
      [PAGE]: runPage({
        status: 'finished',
        ended_at: '2026-11-24T12:01:00Z',
        verb: 'doctor',
        verdict: { result: 'incomplete', exit_code: 2, finished: 'x', verified: true },
        findings: {
          steps: [],
          doctor_diff: [
            { stack: 'shop', name: 'nginx', code: 'nginx:render', routes: 3, diff: '+ /api' },
            { stack: 'store', name: 'unknown_step', code: 'unknown_step:x' },
          ],
          incomplete: [],
        },
      }),
    })
    const words = wrapper.findAll('[data-test="check-words"]').map((w) => w.text())
    expect(words).toEqual([
      'shop · render nginx for 3 routes: + /api',
      `store · ${BUILT_IN.en?.outcome.diff_step}`,
    ])
  })

  it('says the plain outcome when the facts say nothing it knows', async () => {
    const { wrapper } = await view({
      [PAGE]: finished({
        verb: 'gc',
        findings: { steps: [], doctor_diff: null, incomplete: [] },
      }),
    })
    expect(wrapper.find('[data-test="outcome"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="summary"]').text()).toContain(
      BUILT_IN.en?.run.outcome.incomplete,
    )
  })
})

// DM-317: the Panel's own server is a server of the Panel -- its update
// restarts the Panel in the middle of the run.
describe('a run through the restart of the Panel', () => {
  function logLine(seq: number, text: string) {
    return {
      event: 'log',
      seq,
      at: `2026-11-24T12:00:0${seq}.000Z`,
      phase: 'main',
      stack: 'alpha',
      name: 'up',
      stream: 'stdout',
      line: text,
    }
  }

  it('test_probe_DM_317_the_run_page_outlives_the_restart', async () => {
    // The stream cut (nginx 502/504 closes an EventSource for good): the page
    // says why, opens a new stream after its pause -- again after a second
    // cut, the pause grown -- reads the page again, and every line is once
    // (the new stream sends them from the first); the outcome comes after.
    vi.useFakeTimers()
    try {
      let reads = 0
      const { wrapper, streams } = await view({
        [PAGE]: () => {
          reads += 1
          return new Response(JSON.stringify(runPage()), { status: 200 })
        },
      })
      streams[0]?.send('line', logLine(1, 'one'))
      streams[0]?.send('line', logLine(2, 'two'))
      streams[0]?.send('error', null)
      await flushPromises()
      expect(streams[0]?.closed).toBe(true)
      expect(wrapper.get('[data-test="restarting"]').text()).toBe(BUILT_IN.en?.restart.note)
      expect(streams).toHaveLength(1)
      await vi.advanceTimersByTimeAsync(2000)
      expect(streams).toHaveLength(2)
      streams[1]?.send('error', null)
      await vi.advanceTimersByTimeAsync(2000)
      expect(streams).toHaveLength(2) // the pause grew to 4 s
      await vi.advanceTimersByTimeAsync(2000)
      expect(streams).toHaveLength(3)
      expect(reads).toBe(3)
      for (const [seq, text] of [
        [1, 'one'],
        [2, 'two'],
        [3, 'three'],
      ] as const) {
        streams[2]?.send('line', logLine(seq, text))
      }
      await flushPromises()
      expect(wrapper.find('[data-test="restarting"]').exists()).toBe(false)
      const log = wrapper.get('[data-test="log"]').text()
      expect(log.match(/one/g)).toHaveLength(1)
      expect(log.match(/two/g)).toHaveLength(1)
      expect(log).toContain('three')
      streams[2]?.send('status', { status: 'finished' })
      await flushPromises()
      expect(streams[2]?.closed).toBe(true)
      streams[2]?.send('error', null) // a closed stream ends: no new one
      await vi.advanceTimersByTimeAsync(60000)
      expect(streams).toHaveLength(3)
    } finally {
      vi.useRealTimers()
    }
  })
})

// DM-312: "Stop the run" on a run that runs; the key looked at on a run that
// is over without access, this run again once it works (changed by DM-377: the
// button is "Check the key" -- dm377.spec.ts has the run that waits).
describe('a run stopped, a key added', () => {
  const COMMANDS = 'POST /api/v1/servers/s1/commands'

  it('test_probe_DM_312_a_running_run_is_stopped', async () => {
    const posted: unknown[] = []
    const { wrapper, asked } = await view({
      [PAGE]: runPage({ status: 'running', can_stop: true }),
      [COMMANDS]: (body: unknown) => {
        posted.push(body)
        return new Response(JSON.stringify({ id: 'c9' }), { status: 201 })
      },
    })
    expect(wrapper.find('[data-test="stop-go"]').exists()).toBe(false)
    await wrapper.get('[data-test="stop-ask"]').trigger('click')
    await wrapper.get('[data-test="stop-cancel"]').trigger('click')
    expect(posted).toEqual([]) // asked twice: a cancel sends nothing
    await wrapper.get('[data-test="stop-ask"]').trigger('click')
    await wrapper.get('[data-test="stop-go"]').trigger('click')
    await flushPromises()
    expect(posted).toEqual([{ verb: 'stop-run', args: { run_id: 'r1' }, confirmed: true }])
    expect(wrapper.get('[data-test="stop-asked"]').text()).toBe(BUILT_IN.en?.run.stop.asked)
    expect(asked.filter((a) => a.method === 'POST')).toHaveLength(1)
    // a run that may not be stopped, or is over: no button
    for (const page of [
      runPage({ status: 'running', can_stop: false }),
      runPage({ status: 'finished', can_stop: true }),
    ]) {
      const other = await view({ [PAGE]: page })
      expect(other.wrapper.find('[data-test="stop-run"]').exists()).toBe(false)
    }
  })

  it('test_probe_DM_312_the_key_added_runs_the_deploy_again', async () => {
    const wait = {
      run_id: 'r1',
      repo: 'git@github.com:o/a.git',
      key: 'ssh-ed25519 AAAA',
      page: null,
      write: false,
      why: null,
      state: 'not_granted',
      reason: 'deploy_key:no-access',
      opened_at: '2026-12-15T12:00:00Z',
      attempt: null,
    }
    const posted: unknown[] = []
    const { wrapper } = await view({
      [PAGE]: runPage({ status: 'finished', can_key_check: true, key_wait: wait as never }),
      [COMMANDS]: (body: unknown) => {
        posted.push(body)
        return new Response(JSON.stringify({ id: 'c7' }), { status: 201 })
      },
    })
    await wrapper.get('[data-test="key-added-go"]').trigger('click')
    await flushPromises()
    expect(posted).toEqual([{ verb: 'key-check', args: {}, confirmed: true, repeat_run: 'r1' }])
    // the pair: a person who may not look at the keys has no button
    const other = await view({
      [PAGE]: runPage({ status: 'finished', can_key_check: false, key_wait: wait as never }),
    })
    expect(other.wrapper.find('[data-test="key-added"]').exists()).toBe(false)
  })

  it('test_probe_DM_249_front_run_marked_via_assistant', async () => {
    const mark = BUILT_IN.en?.w.by.mcp
    const by = (started_by: RunPage['started_by']) =>
      view({ [PAGE]: runPage({ status: 'finished', started_by }) })
    const other = await by({ kind: 'person', user_id: 'u2', name: 'Bo', via: 'mcp' })
    expect(other.wrapper.get('[data-test="who"]').text()).toBe(`Bo · ${mark}`)
    // mine
    const mine = await by({ kind: 'person', user_id: 'me', name: 'Me', via: 'mcp' })
    useMeStore().me = {
      user: { id: 'me', telegram_id: 9, first_name: 'Me', username: null },
      is_superadmin: false,
      projects: [],
      panel_grants: [],
    }
    await flushPromises()
    expect(mine.wrapper.get('[data-test="who"]').text()).toBe(`${BUILT_IN.en?.w.by.you} · ${mark}`)
    // the pair: a button of the Panel, and no way said, have no mark
    for (const via of ['panel', null] as const) {
      const plain = await by({ kind: 'person', user_id: 'u2', name: 'Bo', via })
      expect(plain.wrapper.get('[data-test="who"]').text()).toBe('Bo')
    }
  })
})
