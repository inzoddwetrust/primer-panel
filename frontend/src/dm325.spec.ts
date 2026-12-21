import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { codeText } from './codes'
import { wanted, type Shown } from './passport'
import type { Button } from './server'
import type { Me } from './stores/me'
import { page } from './testing'
import PassportView from './components/PassportTab.vue'
import ServerView from './views/ServerView.vue'

// Probes of DM-325, DM-312 (reopened) and the rest of DM-323, the page's
// side: the block "Auto-update" of a test server; the search in the logs by
// a pattern and its containers; a passport pasted; the warning of a check
// the passport turns off said. The names are neutral (the owner's rule).

const P = '/api/v1/servers/s1'
const TOKEN = 'pu_' + 'a'.repeat(43)
const ADDRESS = 'https://api.example.com/hook/update'

function me(permissions: string[] = ['passport', 'deploy_test']): Me {
  return {
    user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
    is_superadmin: false,
    projects: [
      {
        project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
        is_admin: false,
        permissions,
      },
    ],
    panel_grants: [],
  }
}

function head(role = 'test') {
  return {
    id: 's1',
    name: 'alpha-test',
    role,
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-17T10:00:00Z',
    machine_version: '0.1.27',
    machine_release: '0.1.27',
    verdict: null,
    stacks: [
      {
        stack: 'shop',
        release: 'v1.1.0',
        services: [],
        entries: [
          {
            entry: 'shop',
            persistent: false,
            services: [
              { service: 'app', state: 'running', health: 'healthy' },
              { service: 'worker', state: 'running', health: 'healthy' },
            ],
          },
        ],
      },
    ],
    health: null,
    ssl: null,
    measured_at: '2026-12-17T10:00:00Z',
    reasons: [],
  }
}

function button(verb: string): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name: 'never',
    destructive_options: {},
    sure_below: null,
  }
}

function block(dailyAt: string | null = '06:00') {
  return {
    token: TOKEN,
    branch: 'deploy-machine',
    daily_at: dailyAt,
    address: ADDRESS,
    last: { state: 'none', reason: null, commit: null, run_url: null },
  }
}

async function card(
  server: unknown = head(),
  answers: Record<string, unknown> = {},
  buttons: Button[] = [button('update'), button('logs-find'), button('logs-tail')],
) {
  return page(ServerView, { serverId: 's1' }, me(), {
    [`GET ${P}`]: server,
    [`GET ${P}/runs`]: [],
    [`GET ${P}/commands`]: [],
    [`GET ${P}/verbs`]: buttons,
    [`GET ${P}/key-wait`]: null,
    [`GET ${P}/backups`]: { store: true, own: [], others: [] },
    [`GET ${P}/auto-update`]: null,
    [`POST ${P}/commands`]: { id: '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71', state: 'queued' },
    ...answers,
  })
}

describe('DM-325, DM-312, DM-323', () => {
  it('test_probe_DM_325_the_auto_update_block', async () => {
    // Set up: the branch and the time in a window; then the token in the
    // open, its address, a call, "New" and "Revoke" -- each asked first.
    // changed by FIX DM-344: the block says what it follows; the token, the
    // address, the call, "New", "Revoke" and "Change" are in the window "For
    // developers", opened by its link
    const made = block()
    const { wrapper, asked } = await card(head(), {
      [`PUT ${P}/auto-update`]: made,
      [`POST ${P}/auto-update/token`]: { ...made, token: 'pu_' + 'b'.repeat(43) },
      [`DELETE ${P}/auto-update`]: () => new Response(null, { status: 204 }),
    })
    const box = () => wrapper.get('[data-test="auto-update"]')
    await box().get('[data-test="auto-setup"]').trigger('click')
    await wrapper.get('[data-test="auto-branch-field"]').setValue('deploy-machine')
    await wrapper.get('[data-test="auto-at"]').setValue('06:00')
    // the person's clock four hours east of UTC: the Panel keeps 02:00
    const zone = process.env.TZ
    process.env.TZ = 'Asia/Tbilisi'
    try {
      await wrapper.get('[data-test="auto-form"]').trigger('submit')
      await flushPromises()
    } finally {
      process.env.TZ = zone
    }
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { branch: 'deploy-machine', daily_at: '02:00' },
    ])
    expect(box().get('[data-test="auto-branch"]').text()).toBe('deploy-machine')
    expect(wrapper.find('[data-test="auto-token"]').exists()).toBe(false)
    await box().get('[data-test="auto-developers"]').trigger('click')
    expect(box().get('[data-test="auto-token"]').text()).toBe(TOKEN)
    expect(box().get('[data-test="auto-example"]').text()).toBe(
      `curl -X POST -H "Authorization: Bearer ${TOKEN}" ${ADDRESS}`,
    )
    await box().get('[data-test="auto-new"]').trigger('click')
    expect(asked.filter((a) => a.method === 'POST' && a.path.endsWith('/token'))).toEqual([])
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(box().get('[data-test="auto-token"]').text()).toBe('pu_' + 'b'.repeat(43))
    await box().get('[data-test="auto-revoke"]').trigger('click')
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'DELETE').map((a) => a.path)).toEqual([
      `${P}/auto-update`,
    ])
    expect(box().find('[data-test="auto-token"]').exists()).toBe(false)
    // the daily time off: no time sent
    const off = await card(head(), { [`PUT ${P}/auto-update`]: block(null) })
    await off.wrapper.get('[data-test="auto-setup"]').trigger('click')
    await off.wrapper.get('[data-test="auto-branch-field"]').setValue('deploy-machine')
    await off.wrapper.get('[data-test="auto-daily-on"]').setValue(false)
    await off.wrapper.get('[data-test="auto-form"]').trigger('submit')
    await flushPromises()
    expect(off.asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { branch: 'deploy-machine', daily_at: null },
    ])
    expect(off.wrapper.get('[data-test="auto-follows"]').text()).toContain('No daily update')
    // the pair: a prod server -- no block; a person who may not update sees
    // the token, no button
    const prod = await card(head('prod'))
    expect(prod.wrapper.find('[data-test="auto-update"]').exists()).toBe(false)
    const reader = await card(head(), { [`GET ${P}/auto-update`]: block() }, [])
    expect(reader.wrapper.find('[data-test="auto-now"]').exists()).toBe(false)
    await reader.wrapper.get('[data-test="auto-developers"]').trigger('click')
    expect(reader.wrapper.get('[data-test="auto-token"]').text()).toBe(TOKEN)
    expect(reader.wrapper.find('[data-test="auto-new"]').exists()).toBe(false)
    expect(reader.wrapper.find('[data-test="auto-edit"]').exists()).toBe(false)
  })

  it('test_probe_DM_312_a_pattern_and_the_containers', async () => {
    // One request: a pattern as grep -E takes it, the containers chosen
    // (none -- all), since and lines; a pattern the machine refuses is its
    // words on the screen.
    // changed by FIX DM-344: the form stands in the card "Search in logs";
    // "Where" is a stack of the server -- its containers -- or everywhere;
    // the per-container "⌕" and the window are no more
    const PATTERN = '"event": "(agent\\.call|connection\\.(health|state)|callback\\.received)'
    const { wrapper, asked } = await card()
    const box = () => wrapper.get('[data-test="log-search"]')
    expect(wrapper.find('[data-test="log-window"]').exists()).toBe(false)
    expect(
      box()
        .findAll('[data-test="log-where"] option')
        .map((o) => o.text()),
    ).toEqual(['Everywhere', 'shop'])
    await box().get('[data-test="log-text"]').setValue(PATTERN)
    await box().get('[data-test="log-where"]').setValue('shop')
    await box().get('[data-test="log-since"]').setValue('24h')
    await box().get('[data-test="log-lines"]').setValue('40')
    await box().get('[data-test="log-go"]').trigger('click')
    await flushPromises()
    const sent = asked.filter((a) => a.method === 'POST' && a.path === `${P}/commands`)
    expect(sent.map((a) => a.body)).toEqual([
      {
        verb: 'logs-find',
        args: {
          pattern: PATTERN,
          since: '24h',
          lines: '40',
          containers: ['shop:app', 'shop:worker'],
        },
        confirmed: true,
      },
    ])
    // the pair: everywhere -- no container sent (all)
    const all = await card()
    await all.wrapper.get('[data-test="log-text"]').setValue('b08799b2')
    await all.wrapper.get('[data-test="log-since"]').setValue('24h')
    await all.wrapper.get('[data-test="log-lines"]').setValue('40')
    await all.wrapper.get('[data-test="log-go"]').trigger('click')
    await flushPromises()
    const plain = all.asked.filter((a) => a.method === 'POST' && a.path === `${P}/commands`)
    expect(plain.map((a) => (a.body as { args: unknown }).args)).toEqual([
      { pattern: 'b08799b2', since: '24h', lines: '40' },
    ])
    // a pattern the machine refuses: its words in the card, the form stays
    const refused = await card(head(), {
      [`POST ${P}/commands`]: () =>
        new Response(
          JSON.stringify({
            error: { class: 'validation', message: 'the arguments of logs-find: an unbalanced (' },
          }),
          { status: 422 },
        ),
    })
    const search = refused.wrapper.get('[data-test="log-search"]')
    await search.get('[data-test="log-text"]').setValue('(')
    await search.get('[data-test="log-since"]').setValue('1h')
    await search.get('[data-test="log-lines"]').setValue('10')
    await search.get('[data-test="log-go"]').trigger('click')
    await flushPromises()
    expect(search.find('[data-test="api-error"]').exists()).toBe(true)
    expect(search.find('[data-test="log-form"]').exists()).toBe(true)
    expect(search.find('[data-test="log-found"]').exists()).toBe(false)
  })

  it('test_probe_DM_323_a_passport_pasted', async () => {
    // A phone uploads no file: the passport's text pasted is checked the same
    // way, with the same "was -> will be"; the pair -- nothing pasted, nothing
    // asked.
    const shown: Shown = {
      state: 'ready',
      base: 7,
      version: 7,
      fields: [{ path: ['product', 'ref'], value: 'main' }],
      secrets: [],
      tls: [],
      rules: [],
      problems: [],
      apply: { version: 7, state: 'applied' },
      copy: { version: 7, behind: false, error: null, next_at: null },
      store: 'primer-ops',
      panel_key: 'k',
    }
    const CHECK = `POST ${P}/passport/file/check`
    const { wrapper, asked } = await page(PassportView, { serverId: 's1' }, me(), {
      [`GET ${P}`]: head(),
      [`GET ${P}/passport`]: shown,
      [CHECK]: {
        problems: [],
        secrets: [],
        known: [],
        name: 'alpha-test',
        role: 'test',
        domains: {},
        fields: [{ path: 'product.ref', panel: 'main', store: 'deploy-machine' }],
        secret_changes: [],
      },
    })
    await wrapper.get('[data-test="replace-passport"]').trigger('click')
    const take = () => wrapper.get('[data-test="replace-take"]').element as HTMLButtonElement
    expect(take().disabled).toBe(true)
    const TEXT = 'schema: 1\nproduct:\n  ref: deploy-machine\n'
    await wrapper.get('[data-test="replace-paste"]').setValue(TEXT)
    await wrapper.get('[data-test="replace-take"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.path === `${P}/passport/file/check`).map((a) => a.body)).toEqual([
      { passport: TEXT },
    ])
    const rows = wrapper.get('[data-test="replace-diff"]').findAll('tbody tr')
    expect(rows.map((r) => r.findAll('td').map((td) => td.text()))).toEqual([
      ['product.ref', 'main', 'deploy-machine'],
    ])
  })

  it('a domain the version declares under a condition says it (the pin v0.1.28)', () => {
    const shown = {
      state: 'ready',
      fields: [],
      secrets: [],
    } as unknown as Shown
    const fact = {
      ref: 'v1.2.0',
      commit: 'c',
      domains: [
        { name: 'frontend', stack: 'shop', when: null },
        { name: 'auth', stack: 'shop', when: 'login' },
      ],
      options: [],
      asked: [],
      params: [],
      verbs: [],
    }
    expect(wanted(shown, fact).map((w) => [w.path.join('.'), w.when, w.required])).toEqual([
      ['domains.frontend', null, true],
      ['domains.auth', 'login', false],
    ])
  })

  it('test_probe_DM_323_check_off_said', () => {
    // Every step's warning of a check turned off is said in words, with what
    // the check saw; the pair -- a code no catalog knows stays unknown.
    expect(codeText('en', 'ssl:check-off', { check: 'dns' })).toBe(
      'the check dns is off by the passport',
    )
    expect(codeText('en', 'os:check-off-saw', { check: 'os', saw: 'Debian 12' })).toBe(
      'the check os is off by the passport; it would have stopped here: Debian 12',
    )
    expect(codeText('en', 'ssl:check-offs', { check: 'dns' })).toBeNull()
    expect(codeText('en', 'check-off', { check: 'dns' })).toBeNull()
  })
})
