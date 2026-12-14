import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import FleetView from './FleetView.vue'
import { page } from '../testing'
import { BUILT_IN } from '../texts'
import type { FleetServer } from '../fleet'

const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: false,
  projects: [],
  panel_grants: [],
}
const NO_DATA = BUILT_IN.en?.fleet.no_data ?? ''

function server(name: string, extra: Partial<FleetServer> = {}): FleetServer {
  return {
    id: name,
    name,
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-11-24T12:00:00Z',
    machine_version: '0.1.9',
    machine_release: '0.1.9',
    verdict: {
      run_id: 'r',
      verb: 'update',
      result: 'green',
      finished: '2026-11-24T11:00:00Z',
      verified: true,
    },
    stacks: [{ stack: 'alpha', release: 'v1.2.0', services: null }],
    health: { healthy: 2, unhealthy: 0, starting: 0, none: 0 },
    ssl: { mode: 'letsencrypt', expires: '2027-02-01T00:00:00Z', renews_from: null },
    measured_at: '2026-11-24T12:00:00Z',
    reasons: [],
    // DM-221: the fields of the card the API gives now
    resources: null,
    machine_update: null,
    ...extra,
  }
}

afterEach(() => {
  vi.useRealTimers()
})

describe('the fleet', () => {
  it('test_probe_DM_154_no_value_without_data', async () => {
    // Changed by DM-229, by the dispatcher's word: names of the data are neutral.
    // Every field with no data says "no data" -- never a zero or a blank it
    // did not get. The pair: a zero that came is shown as zero.
    // Changed by DM-221, by the dispatcher's word: the table of the fleet by
    // the canvas -- its columns "last action", "link", "machine" and the card
    // "nearest certificate"; the invariant is as it was.
    const bare = server('bare', {
      heartbeat_at: null,
      machine_version: null,
      verdict: null,
      stacks: null,
      health: null,
      ssl: null,
      measured_at: null,
      reasons: ['no-heartbeat'],
    })
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [bare] })
    for (const field of ['verdict', 'heartbeat', 'machine']) {
      expect(wrapper.get(`[data-test="server-bare"] [data-test="${field}"]`).text()).toBe(NO_DATA)
    }
    expect(wrapper.get('[data-test="sum-ssl"] b').text()).toBe(NO_DATA)
    // the pair: a zero that came -- no server works of one
    expect(wrapper.get('[data-test="sum-working"] b').text()).toBe('0 of 1')
    // no field of the mockup without a source: no backup, no drift
    expect(wrapper.html()).not.toMatch(/backup|drift/i)
  })

  it('shows the servers in the API’s order, with their reasons', async () => {
    const first = server('z-red', { reasons: ['no-heartbeat', 'machine-behind'] })
    const second = server('a-green')
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [first, second] })
    // changed by DM-221: the name's cell carries the role's word under it; the
    // reasons are the dictionary's words beside the state, none for a green one
    const names = wrapper.findAll('[data-test="name"] a').map((cell) => cell.text())
    expect(names).toEqual(['z-red', 'a-green'])
    expect(wrapper.get('[data-test="server-z-red"] [data-test="reasons"]').text()).toContain(
      BUILT_IN.en?.w.reason['no-heartbeat'],
    )
    expect(wrapper.findAll('[data-test="server-a-green"] [data-test^="reason-"]')).toHaveLength(0)
    expect(wrapper.get('[data-test="server-a-green"] [data-test="reasons"]').text()).toBe(
      BUILT_IN.en?.w.state.ok,
    )
  })

  it('shows each server’s address with "Copy" (DM-310)', async () => {
    const seen = server('a-seen', { ip: '38.180.114.142' })
    const blind = server('b-blind')
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [seen, blind] })
    const cell = wrapper.get('[data-test="server-a-seen"] [data-test="ip"]')
    expect(cell.text()).toContain('38.180.114.142')
    expect(cell.find('[data-test="copy-ip-a-seen"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="server-b-blind"] [data-test="ip"]').text()).toBe(NO_DATA)
  })

  it('counts a server whose machine is behind as working, with an update apart (DM-241)', async () => {
    // the live check of v0.1.5: "0 of 2 working" when only the machines were behind
    const behind = (name: string) =>
      server(name, { machine_version: '0.1.8', reasons: ['machine-behind'] })
    const { wrapper } = await page(FleetView, {}, ME, {
      'GET /api/v1/servers': [behind('b1'), behind('b2')],
    })
    expect(wrapper.get('[data-test="sum-working"] b').text()).toBe('2 of 2')
    expect(wrapper.get('[data-test="server-b1"] [data-test="reasons"] .pill').text()).toBe(
      BUILT_IN.en?.w.state.ok,
    )
    expect(wrapper.get('[data-test="server-b1"] [data-test="update-due"]').text()).toBe(
      BUILT_IN.en?.fleet.update_due,
    )
    expect(wrapper.find('[data-test="reason-machine-behind"]').exists()).toBe(false)
    // the pair: another reason still takes a server out of the working ones
    const red = await page(FleetView, {}, ME, {
      'GET /api/v1/servers': [behind('b1'), server('r', { reasons: ['verdict-red'] })],
    })
    expect(red.wrapper.get('[data-test="sum-working"] b').text()).toBe('1 of 2')
  })

  it('says a machine updated green, before its fresh data, as awaited (DM-241)', async () => {
    const updated = server('u', {
      machine_version: '0.1.8',
      reasons: ['machine-behind'],
      measured_at: '2026-11-24T10:59:00Z',
      verdict: {
        run_id: 'r9',
        verb: 'self-update',
        result: 'green',
        finished: '2026-11-24T11:00:00Z',
        verified: true,
      },
      machine_update: { from: '0.1.8', to: '0.1.9', run_id: 'r9' },
    })
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [updated] })
    expect(wrapper.get('[data-test="awaiting-fresh"]').text()).toBe(
      BUILT_IN.en?.fleet.awaiting_fresh,
    )
    expect(wrapper.find('[data-test="update-due"]').exists()).toBe(false)
    // the pair: a fresh measure after the run -- the machine is behind again
    const measured = await page(FleetView, {}, ME, {
      'GET /api/v1/servers': [{ ...updated, measured_at: '2026-11-24T11:01:00Z' }],
    })
    expect(measured.wrapper.find('[data-test="awaiting-fresh"]').exists()).toBe(false)
    expect(measured.wrapper.find('[data-test="update-due"]').exists()).toBe(true)
    // and a red update made nothing new: the machine is behind, said so
    const red = await page(FleetView, {}, ME, {
      'GET /api/v1/servers': [
        {
          ...updated,
          verdict: { ...updated.verdict!, result: 'red' },
          reasons: ['machine-behind', 'verdict-red'],
        },
      ],
    })
    expect(red.wrapper.find('[data-test="awaiting-fresh"]').exists()).toBe(false)
    expect(red.wrapper.find('[data-test="update-due"]').exists()).toBe(true)
  })

  it('connects a server on the screen of the connection, its project chosen there (DM-244)', async () => {
    const owner = { ...ME, is_superadmin: true }
    const { wrapper } = await page(FleetView, {}, owner, { 'GET /api/v1/servers': [] })
    expect(wrapper.get('[data-test="connect"]').attributes('href')).toBe('/servers/new')
    // the pair: one who may add a server nowhere sees no button
    const plain = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [] })
    expect(plain.wrapper.find('[data-test="connect"]').exists()).toBe(false)
  })

  it('refreshes every server from GitHub: counts, marks, takes the marked (DM-246)', async () => {
    const owner = { ...ME, is_superadmin: true, store: 'primer-ops' }
    const { wrapper, asked } = await page(FleetView, {}, owner, {
      'GET /api/v1/servers': [],
      'GET /api/v1/passports/store': [
        { id: 'a1', name: 'alpha-1', base: 4, changes: 3, same: false, said: null },
        { id: 'a2', name: 'alpha-2', base: 2, changes: 0, same: true, said: null },
        { id: 'a3', name: 'alpha-3', base: 1, changes: null, same: false, said: 'sops: no key' },
      ],
      'POST /api/v1/passports/store': [{ id: 'a1', version: 5 }],
    })
    await wrapper.get('[data-test="store-every-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="store-every-open"]').text()).toBe(
      'Refresh from GitHub primer-ops',
    )
    expect(wrapper.get('[data-test="store-row-alpha-2"]').text()).toContain('same')
    expect(wrapper.get('[data-test="store-row-alpha-3"]').text()).toContain('sops: no key')
    expect(wrapper.get('[data-test="store-every-take"]').text()).toBe('Replace the marked: 1')
    await wrapper.get('[data-test="store-every-take"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { servers: [{ id: 'a1', base: 4 }] },
    ])
    expect(wrapper.find('[data-test="store-every"]').exists()).toBe(false)
  })

  it('says a verdict whose signature does not hold', async () => {
    const forged = server('forged', {
      verdict: {
        run_id: 'r',
        verb: 'update',
        result: 'green',
        finished: '2026-11-24T11:00:00Z',
        verified: false,
      },
      reasons: ['verdict-unverified'],
    })
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [forged] })
    expect(wrapper.get('[data-test="verdict"]').text()).toContain(BUILT_IN.en?.fleet.unverified)
  })

  it('reads the fleet again every 30 s, and stops when the page goes', async () => {
    vi.useFakeTimers()
    const { wrapper, asked } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [] })
    const reads = () => asked.filter((a) => a.path === '/api/v1/servers').length
    expect(reads()).toBe(1)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(reads()).toBe(2)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(90_000)
    expect(reads()).toBe(2)
    await flushPromises()
  })

  it('names no servers and shows an error of the API', async () => {
    const none = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [] })
    expect(none.wrapper.find('[data-test="no-servers"]').exists()).toBe(true)
    const failed = await page(FleetView, {}, ME, {
      'GET /api/v1/servers': () =>
        new Response('{"error":{"class":"unavailable","message":"down"}}', { status: 503 }),
    })
    expect(failed.wrapper.get('[data-test="error-class"]').text()).toBe('unavailable')
  })

  it('says "everywhere" only of what it knows (DM-221 fix 2)', async () => {
    const known = server('known')
    const unknown = server('unknown', { machine_version: null })
    const { wrapper } = await page(FleetView, {}, ME, { 'GET /api/v1/servers': [known, unknown] })
    const card = wrapper.get('[data-test="sum-machine"]').text()
    expect(card).not.toContain('everywhere')
    expect(card).toContain('known on 1 of 2')
  })
})
