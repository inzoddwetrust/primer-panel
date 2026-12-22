import { describe, expect, it, vi } from 'vitest'
import CommandView from './CommandView.vue'
import { BUILT_IN } from '../texts'
import { page } from '../testing'

// The screen right after a button (DM-229): it waits for the server, follows
// the command, and goes to the run once there is one.

const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
}
const ID = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'
const PATH = `GET /api/v1/servers/s1/commands/${ID}`
const RUN = '2026-11-29T12:00:00Z-ab12'
const en = BUILT_IN.en

function command(state: string, extra: Record<string, unknown> = {}) {
  return { id: ID, verb: 'doctor', state, refusal: null, run_id: null, ...extra }
}

async function screen(answer: unknown) {
  return page(CommandView, { serverId: 's1', commandId: ID }, ME, {
    'GET /api/v1/servers/s1': { name: 'alpha-test' },
    [PATH]: answer,
  })
}

describe('a command waiting for its server', () => {
  it('says the server has not taken it yet, by words', async () => {
    const { wrapper } = await screen(command('queued'))
    expect(wrapper.get('[data-test="command-state"]').text()).toBe(en?.cmd.state.queued)
    expect(wrapper.get('[data-test="command-says"]').text()).toContain(en?.cmd.queued.title)
    expect(wrapper.get('[data-test="command-verb"]').text()).toBe(en?.w.verb.doctor.done)
    wrapper.unmount()
  })

  it('goes to the run once the server made one', async () => {
    const { router, wrapper } = await screen(command('taken', { run_id: RUN }))
    expect(router.currentRoute.value.name).toBe('run')
    expect(router.currentRoute.value.params).toEqual({ serverId: 's1', runId: RUN })
    wrapper.unmount()
  })

  it('says a refusal in words, its code in the details', async () => {
    const { wrapper, router } = await screen(command('refused', { refusal: 'verb-unknown' }))
    expect(wrapper.get('[data-test="command-says"]').text()).toContain(
      en?.cmd.refused['verb-unknown'],
    )
    expect(wrapper.get('[data-test="command-code"]').text()).toBe('verb-unknown')
    expect(router.currentRoute.value.name).not.toBe('run')
  })

  it('says the machine reason of a refusal before a run, in words (DM-241)', async () => {
    const { wrapper } = await screen(
      command('refused', {
        refusal: 'refused-before-run',
        refusal_reason: {
          schema: 'cli-refusal.v1',
          refused: 'no-database-url',
          params: { verb: 'db dump', entry: 'store' },
        },
      }),
    )
    expect(wrapper.get('[data-test="command-reason"]').text()).toBe(
      'db dump: store has no DATABASE_URL in its app',
    )
  })

  it('says a refusal before a run in words (DM-238)', async () => {
    const { wrapper } = await screen(command('refused', { refusal: 'refused-before-run' }))
    expect(wrapper.get('[data-test="command-says"]').text()).toContain(
      en?.cmd.refused['refused-before-run'],
    )
  })

  it('gives a taken command its time to begin a run: 10 minutes (DM-238)', async () => {
    // changed by DM-241: the moment is the test's own now -- a fixed date made
    // the test's colour the calendar's (red from 1.12)
    const taken = new Date()
    const { wrapper } = await screen(command('taken', { taken_at: taken.toISOString() }))
    const at = new Date(taken.getTime() + 600_000)
    const clock = new Intl.DateTimeFormat('en', { hour: '2-digit', minute: '2-digit' }).format(at)
    expect(wrapper.get('[data-test="command-deadline"]').text()).toContain(clock)
    wrapper.unmount()
    // queued: no time yet
    const queued = await screen(command('queued'))
    expect(queued.wrapper.find('[data-test="command-deadline"]').exists()).toBe(false)
    queued.wrapper.unmount()
  })

  it('says the server never took it', async () => {
    const { wrapper } = await screen(command('expired'))
    expect(wrapper.get('[data-test="command-says"]').text()).toContain(en?.cmd.expired.title)
  })

  it('is "not found" for a command it cannot see', async () => {
    const { wrapper } = await screen(undefined)
    expect(wrapper.find('[data-test="not-found"]').exists()).toBe(true)
  })
})

// DM-317: the Panel restarts in the middle of its own update -- the command's
// screen says so and goes on asking, never an error box.
describe('a command through the restart of the Panel', () => {
  it('says the Panel is not answering, then follows the command again', async () => {
    vi.useFakeTimers()
    try {
      const answers = [502, 504, 200]
      const { wrapper } = await screen(() => {
        const status = answers.shift() ?? 200
        return status === 200
          ? new Response(JSON.stringify(command('taken')), { status })
          : new Response('<html>bad gateway</html>', { status })
      })
      expect(wrapper.get('[data-test="restarting"]').text()).toBe(en?.restart.note)
      expect(wrapper.find('[data-test="api-error"]').exists()).toBe(false)
      await vi.advanceTimersByTimeAsync(2000)
      expect(wrapper.find('[data-test="restarting"]').exists()).toBe(true)
      await vi.advanceTimersByTimeAsync(2000)
      expect(wrapper.find('[data-test="restarting"]').exists()).toBe(false)
      expect(wrapper.get('[data-test="command-state"]').text()).toBe(en?.cmd.state.taken)
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows any other failure as before', async () => {
    const { wrapper } = await screen(
      () =>
        new Response('{"error":{"class":"forbidden","message":"No"}}', {
          status: 403,
        }),
    )
    expect(wrapper.find('[data-test="restarting"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="api-error"]').exists()).toBe(true)
    wrapper.unmount()
  })
})

describe('a command an AI assistant gave (DM-249)', () => {
  it('test_probe_DM_249_front_command_marked_via_assistant', async () => {
    const mark = en?.w.by.mcp
    const mine = await screen(command('queued', { via: 'mcp', requested_by: 'me' }))
    expect(mine.wrapper.get('[data-test="command-via"]').text()).toBe(`${en?.w.by.you} · ${mark}`)
    mine.wrapper.unmount()
    const other = await screen(command('queued', { via: 'mcp', requested_by: 'someone' }))
    expect(other.wrapper.get('[data-test="command-via"]').text()).toBe(mark)
    other.wrapper.unmount()
    // the pair: a button of the Panel, and an API that says no way, have no mark
    for (const extra of [{ via: 'panel', requested_by: 'me' }, {}]) {
      const plain = await screen(command('queued', extra))
      expect(plain.wrapper.find('[data-test="command-via"]').exists()).toBe(false)
      plain.wrapper.unmount()
    }
  })
})
