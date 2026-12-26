import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import KeyWaitNote from './components/KeyWait.vue'
import ServerView from './views/ServerView.vue'
import type { KeyWait } from './run'
import { page } from './testing'
import { BUILT_IN } from './texts'
import type { Me } from './stores/me'

// DM-235, delivery 1, line 18: "Check the key" in the note of a key wait on
// the server's page as on the run's -- the same press (`lookAtKey`), its
// course, GitHub's answer, a refusal. No right -- neither the button nor the
// words "press “Check the key”". A machine that waits by itself -- as before.
const en = BUILT_IN.en
const ru = BUILT_IN.ru
const RUN = '2026-12-25T12:00:00Z-ab12'
const CID = '00000000-0000-0000-0000-0000000000c1'
const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
} as unknown as Me
const HEAD = {
  id: 's1',
  name: 'alpha-test',
  role: 'test',
  project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
  heartbeat_at: null,
  machine_version: '0.1.37',
  machine_release: '0.1.37',
  verdict: null,
  stacks: null,
  health: null,
  ssl: null,
  measured_at: null,
  reasons: [],
}
const WAIT: KeyWait = {
  run_id: RUN,
  repo: 'git@github.com:o/alpha.git',
  key: 'ssh-ed25519 AAAA alpha-test 203.0.113.7',
  page: 'https://github.com/o/alpha/settings/keys',
  write: false,
  why: null,
  wait_s: null,
  again: false,
  at: '2026-12-25T12:00:03.000Z',
  state: 'waiting',
  reason: null,
  attempt: null,
  can_key_look: true,
}
const look = (attempt: number, result: 'access' | 'refused', answer: string | null) => ({
  ...WAIT,
  attempt: { at: '2026-12-25T12:01:00.000Z', attempt, result, answer, next_s: null, left_s: null },
})

afterEach(() => {
  vi.useRealTimers()
})

function card(wait: () => unknown, extra: Record<string, unknown> = {}) {
  return page(ServerView, { serverId: 's1' }, ME, {
    'GET /api/v1/servers/s1': HEAD,
    'GET /api/v1/servers/s1/runs': [],
    'GET /api/v1/servers/s1/commands': [],
    'GET /api/v1/servers/s1/verbs': [],
    'GET /api/v1/servers/s1/key-wait': () => new Response(JSON.stringify(wait())),
    ...extra,
  })
}

describe('DM-235', () => {
  it('test_probe_DM_235_check_the_key_on_the_card', async () => {
    vi.useFakeTimers()
    let now: unknown = WAIT
    let command: unknown = { state: 'taken', refusal: null }
    const posted: unknown[] = []
    const { wrapper, asked } = await card(() => now, {
      'POST /api/v1/servers/s1/commands': (body: unknown) => {
        posted.push(body)
        return new Response(JSON.stringify({ id: CID }), { status: 201 })
      },
      [`GET /api/v1/servers/s1/commands/${CID}`]: () => new Response(JSON.stringify(command)),
    })
    await flushPromises()
    const button = () => wrapper.get('[data-test="key-check"]')
    expect(button().text()).toBe(en?.key.check)
    expect(wrapper.get('[data-test="key-hint"]').text()).toBe(en?.key.hint_read)
    // the press: the command of the run's page; on its way, the button busy
    await button().trigger('click')
    await vi.advanceTimersByTimeAsync(10)
    expect(posted).toEqual([{ verb: 'key-look', args: { run_id: RUN }, confirmed: true }])
    expect(button().text()).toBe(en?.key.checking)
    // GitHub's answer comes as the wait read again: the look said, the
    // button free again
    now = look(1, 'refused', 'Permission denied (publickey).')
    await vi.advanceTimersByTimeAsync(1100)
    const said = wrapper.get('[data-test="key-attempt"]').text()
    expect(said).toContain('Permission denied (publickey).')
    expect(button().attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="key-unheard"]').exists()).toBe(false)
    // a refusal of the machine: in its words
    command = {
      state: 'refused',
      refusal: 'refused-before-run',
      refusal_reason: { refused: 'key-not-waiting', params: { run_id: RUN } },
    }
    await button().trigger('click')
    await vi.advanceTimersByTimeAsync(1100)
    expect(wrapper.get('[data-test="key-unheard"]').text()).toBe(
      `key-look: ${RUN} waits for no key now`,
    )
    // answered: the wait is read again no oftener than the card reads it
    const reads = () => asked.filter((call) => call.path.endsWith('/key-wait')).length
    const after = reads()
    await vi.advanceTimersByTimeAsync(5000)
    expect(reads()).toBe(after)
    // a press, the page left before the answer: the reads stop
    command = { state: 'taken', refusal: null }
    await button().trigger('click')
    await vi.advanceTimersByTimeAsync(1100)
    const pressed = reads()
    expect(pressed).toBeGreaterThan(after)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(5000)
    expect(reads()).toBe(pressed)
  })

  it('test_probe_DM_235_no_right_no_button_no_words', async () => {
    for (const [wait, button, hint] of [
      [{ ...WAIT, can_key_look: false }, false, en?.key.hint_read_plain],
      [{ ...WAIT, can_key_look: false, write: true }, false, en?.key.hint_write_plain],
      // a machine that waits by itself: as before
      [{ ...WAIT, wait_s: 1800, can_key_look: true }, false, en?.key.hint_read],
      [{ ...WAIT, can_key_look: true }, true, en?.key.hint_read],
    ] as const) {
      const { wrapper } = await card(() => wait)
      await flushPromises()
      expect(wrapper.find('[data-test="key-check"]').exists()).toBe(button)
      expect(wrapper.get('[data-test="key-hint"]').text()).toBe(hint)
      wrapper.unmount()
    }
    expect(en?.key.hint_read_plain).not.toContain('Check the key')
    expect(en?.key.hint_write_plain).not.toContain('Check the key')
    expect(ru?.key.hint_read_plain).not.toContain('Проверить ключ')
    expect(ru?.key.hint_write_plain).not.toContain('Проверить ключ')
  })

  it('test_probe_DM_235_another_tab_sees_the_course', async () => {
    // a look pressed in another tab: here a step of the wait, no error
    const { wrapper } = await page(KeyWaitNote, { wait: look(1, 'refused', 'denied') }, ME, {})
    expect(wrapper.get('[data-test="key-attempt"]').text()).toContain('denied')
    expect(wrapper.find('[data-test="key-unheard"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="api-error"]').exists()).toBe(false)
  })
})
