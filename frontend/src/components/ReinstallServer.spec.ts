import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import ReinstallServer from './ReinstallServer.vue'
import { page } from '../testing'
import type { Me } from '../stores/me'

// DM-406: the window of "Reinstall on a clean system" -- the server's own
// backups as the API gives them, the newest first, written out.
const SERVER = 's1'
const ME: Me = {
  id: 'u1',
  telegram_id: 1,
  first_name: 'Ann',
  username: null,
  is_superadmin: true,
  projects: [],
} as unknown as Me
const NEWEST = {
  id: 'b-new',
  made_at: '2026-12-24T03:00:00Z',
  bytes: 2048,
  databases: 2,
  volumes: 1,
}
const OLDER = { ...NEWEST, id: 'b-old', made_at: '2026-12-20T03:00:00Z', databases: 1 }
const TAKEN = { ...NEWEST, id: 'b-now', made_at: '2026-12-25T09:00:00Z' }
const BACKUPS = `GET /api/v1/servers/${SERVER}/backups`
const REINSTALL = `POST /api/v1/servers/${SERVER}/reinstall`
const MADE = {
  server: { id: SERVER, name: 'alpha-test-1', role: 'test' },
  state: 'waiting',
  command: ' curl … bash install.sh',
  expires_at: '2026-12-25T10:00:00Z',
  registered_at: null,
  install: null,
  running: false,
}

function backups(own: object[]) {
  return { store: true, own, others: [] }
}

async function shown(own: object[], extra: Record<string, unknown> = {}) {
  return page(
    ReinstallServer,
    { serverId: SERVER, name: 'alpha-test-1', connected: true, panel: false },
    ME,
    { [BACKUPS]: backups(own), [REINSTALL]: MADE, ...extra },
  )
}

afterEach(() => {
  vi.useRealTimers()
})

describe('DM-406', () => {
  it('test_probe_DM_406_the_newest_backup_chosen', async () => {
    const { wrapper, asked } = await shown([NEWEST, OLDER])
    const newest = wrapper.get(`[data-test="reinstall-${NEWEST.id}"]`)
    // chosen at once, its date and what it holds beside it
    expect((newest.element as HTMLInputElement).checked).toBe(true)
    const said = newest.element.parentElement?.textContent ?? ''
    expect(said).toContain('2026')
    expect(said).toContain('databases 2, volumes 1')
    expect(
      (wrapper.get(`[data-test="reinstall-${OLDER.id}"]`).element as HTMLInputElement).checked,
    ).toBe(false)
    expect(wrapper.find('[data-test="reinstall-empty"]').exists()).toBe(false)
    await wrapper.get('[data-test="reinstall-go"]').trigger('click')
    await flushPromises()
    const sent = asked.find((a) => `${a.method} ${a.path}` === REINSTALL)
    expect(sent?.body).toEqual({ kind: 'clean', restore: NEWEST.id })
    expect(wrapper.emitted('made')?.[0]).toEqual([MADE])

    // without a backup: said plainly the base will be empty, none sent
    await wrapper.get('[data-test="reinstall-none"]').setValue(true)
    expect(wrapper.get('[data-test="reinstall-empty"]').text()).toContain('empty')
    const none = await shown([])
    expect(none.wrapper.get('[data-test="reinstall-no-backups"]').text()).toContain(
      'the base will be empty',
    )
    await none.wrapper.get('[data-test="reinstall-go"]').trigger('click')
    await flushPromises()
    const plain = none.asked.find((a) => `${a.method} ${a.path}` === REINSTALL)
    expect(plain?.body).toEqual({ kind: 'clean', restore: null })

    // the product standing: no backup goes; the Panel's own server -- that kind alone
    const stands = await shown([NEWEST])
    await stands.wrapper.get('[data-test="reinstall-running"]').setValue(true)
    expect(stands.wrapper.find(`[data-test="reinstall-${NEWEST.id}"]`).exists()).toBe(false)
    await stands.wrapper.get('[data-test="reinstall-go"]').trigger('click')
    await flushPromises()
    const running = stands.asked.find((a) => `${a.method} ${a.path}` === REINSTALL)
    expect(running?.body).toEqual({ kind: 'running', restore: null })
    const panel = await page(
      ReinstallServer,
      { serverId: SERVER, name: 'panel-1', connected: true, panel: true },
      ME,
      { [BACKUPS]: backups([NEWEST]), [REINSTALL]: MADE },
    )
    expect(panel.wrapper.find('[data-test="reinstall-clean"]').exists()).toBe(false)
    expect(panel.wrapper.find('[data-test="reinstall-panel"]').exists()).toBe(true)
  })

  it('test_probe_DM_406_back_up_now_chooses_the_new_backup', async () => {
    vi.useFakeTimers()
    let own = [NEWEST]
    const { wrapper, asked } = await shown([], {
      [BACKUPS]: () => new Response(JSON.stringify(backups(own))),
      [`POST /api/v1/servers/${SERVER}/commands`]: { id: 'c1' },
    })
    await wrapper.get('[data-test="reinstall-backup"]').trigger('click')
    await flushPromises()
    const queued = asked.find((a) => a.path === `/api/v1/servers/${SERVER}/commands`)
    expect(queued?.body).toEqual({ verb: 'backup', args: {}, confirmed: true })
    expect(wrapper.find('[data-test="reinstall-taking"]').exists()).toBe(true)
    // not ready yet: the newest of before stays chosen
    await vi.advanceTimersByTimeAsync(5000)
    expect(
      (wrapper.get(`[data-test="reinstall-${NEWEST.id}"]`).element as HTMLInputElement).checked,
    ).toBe(true)
    // ready: the list comes anew, the new one chosen
    own = [TAKEN, NEWEST]
    await vi.advanceTimersByTimeAsync(5000)
    await flushPromises()
    expect(
      (wrapper.get(`[data-test="reinstall-${TAKEN.id}"]`).element as HTMLInputElement).checked,
    ).toBe(true)
    expect(wrapper.find('[data-test="reinstall-taking"]').exists()).toBe(false)
  })
})
