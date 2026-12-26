import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { baseParse, NodeTypes, type ElementNode, type TemplateChildNode } from '@vue/compiler-dom'
import { flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { commandActs, type Known } from './actions'
import { spaced, unread, wanted, type DeclaredFact, type Shown } from './passport'
import type { Button } from './server'
import type { Me } from './stores/me'
import { page } from './testing'
import PassportView from './components/PassportTab.vue'
import ProjectsView from './views/ProjectsView.vue'
import ServerView from './views/ServerView.vue'

// Probes of DM-323 (the Panel's package 16.12), the page's side: the
// product's commands, the fields of the version in the passport, every input
// in a window, "Copy for AI", a spaced secret warned, one truth after "up",
// "was -> will be", the checks of the machine, the brand alone, the rest of
// the list. The names are neutral (the owner's rule).

const SRC = join(process.cwd(), 'src')
const COMMAND = '0b9f7a52-7c1e-4d3a-9f10-2a6c5e8d4b71'

const FACT: DeclaredFact = {
  ref: 'main',
  commit: '0123456789abcdef0123456789abcdef01234567',
  domains: [
    // changed by DM-325 (the pin v0.1.28): a domain has its `when`
    { name: 'frontend', stack: 'alpha', when: null },
    { name: 'auth', stack: 'alpha', when: null },
  ],
  options: [{ name: 'login', required: false }],
  asked: [{ stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', when: null }],
  params: [{ stack: 'alpha', key: 'TIMEZONE', when: null }],
  verbs: [
    {
      stack: 'alpha',
      name: 'setrole',
      args: ['user', 'role'],
      roles: ['test'],
      destructive: true,
    },
    { stack: 'alpha', name: 'cleanup', args: [], roles: ['prod'], destructive: false },
    { stack: 'alpha', name: 'stats', args: [], roles: null, destructive: false },
  ],
}

function me(permissions: string[] = ['passport', 'deploy_test', 'project_verbs']): Me {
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

function head(role = 'test', extra: Record<string, unknown> = {}) {
  return {
    id: 's1',
    name: 'alpha-test',
    role,
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-16T10:00:00Z',
    machine_version: '0.1.27',
    machine_release: '0.1.27',
    verdict: null,
    stacks: [
      {
        stack: 'shop',
        release: 'v1.1.0',
        services: [],
        entries: [{ entry: 'shop', persistent: false, services: [] }],
      },
    ],
    health: null,
    ssl: null,
    measured_at: '2026-12-16T10:00:00Z',
    reasons: [],
    ...extra,
  }
}

function button(verb: string, name: Button['name'] = 'never'): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name,
    destructive_options: {},
    sure_below: null,
  }
}

function passport(extra: Partial<Shown> = {}): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['product', 'ref'], value: 'main' },
      { path: ['domains', 'frontend'], value: 'test.alpha.example' },
      { path: ['params', 'comms', 'MAIL_DOMAIN'], value: 'mail.alpha.example' },
    ],
    secrets: [
      { stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', state: 'set', value: 'token-0123' },
      { stack: 'comms', key: 'MAILGUN_API_KEY', state: 'switched_off', value: null },
    ],
    tls: [],
    rules: [],
    problems: [],
    apply: { version: 7, state: 'applied' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: 'k',
    checks: [
      { name: 'dns', holds: 'every domain resolves to the box', on: true },
      { name: 'os', holds: 'the host is Ubuntu 24.04', on: false },
    ],
    ...extra,
  }
}

const P = '/api/v1/servers/s1'

async function passportPage(answers: Record<string, unknown> = {}, who: Me = me()) {
  return page(PassportView, { serverId: 's1' }, who, {
    [`GET ${P}`]: head(),
    [`GET ${P}/passport`]: passport(),
    [`POST ${P}/declared`]: { ref: 'main', state: 'read', fact: FACT, run_id: 'r1' },
    [`PUT ${P}/passport/field`]: { version: 8 },
    [`PUT ${P}/passport/secret`]: { version: 8 },
    [`POST ${P}/passport/remove`]: { version: 8 },
    ...answers,
  })
}

// Changed by DM-328 (Р1, the dispatcher's answer 20.12): the keys of the
// passport are edited on the server's page, each in the card of its
// component -- the probes of the keys read that page, its "Server" opened
// (what the version declares is read then). Changed by DM-344 (п.3, Р1,
// Р4): the keys are the passport's tab -- the page opened on it, what the
// version declares read as the tab opens.
async function keysPage(answers: Record<string, unknown> = {}) {
  const found = await card(
    head(),
    {
      [`GET ${P}/passport`]: passport(),
      [`POST ${P}/declared`]: { ref: 'main', state: 'read', fact: FACT, run_id: 'r1' },
      [`PUT ${P}/passport/field`]: { version: 8 },
      [`PUT ${P}/passport/secret`]: { version: 8 },
      [`POST ${P}/passport/remove`]: { version: 8 },
      [`GET ${P}/passport/changes`]: {
        version: 7,
        applied: 7,
        state: 'applied',
        changes: [],
        running: null,
      },
      ...answers,
    },
    '/servers/s1?tab=passport',
  )
  await flushPromises()
  return found
}

async function card(
  server: unknown = head(),
  answers: Record<string, unknown> = {},
  at = '/projects',
) {
  return page(
    ServerView,
    { serverId: 's1' },
    me(),
    {
      [`GET ${P}`]: server,
      [`GET ${P}/runs`]: [],
      [`GET ${P}/commands`]: [],
      [`GET ${P}/verbs`]: [button('verb', 'ask'), button('update')],
      [`GET ${P}/key-wait`]: null,
      [`GET ${P}/backups`]: { store: true, own: [], others: [] },
      [`GET ${P}/declared`]: { ref: 'v1.2.0', state: 'read', fact: FACT, run_id: 'r1' },
      [`POST ${P}/commands`]: { id: COMMAND, state: 'queued', run_id: null },
      ...answers,
    },
    at,
  )
}

function posts(asked: { method: string; path: string; body: unknown }[], path: string) {
  return asked.filter((a) => a.method === 'POST' && a.path === path).map((a) => a.body)
}

describe('DM-323', () => {
  it('test_probe_DM_323_product_commands_are_buttons_with_their_args', async () => {
    // A button each for the commands the installed version declares, on this
    // role; its window asks each argument by name and, destructive, the
    // server's name; queued as the machine's `verb` with its pairs.
    // changed by FIX DM-344: the commands are the options of one choice,
    // "Run" opens the window of the one chosen
    const { wrapper, asked } = await card()
    const group = wrapper.get('[data-test="group-commands"]')
    expect(group.text()).toContain('Product commands')
    const shown = group.findAll('option').map((b) => b.attributes('data-test'))
    expect(shown).toEqual(['button-verb-alpha-setrole', 'button-verb-alpha-stats'])
    expect(wrapper.find('[data-test="dialog-confirm"]').exists()).toBe(false)
    await group.get('[data-test="command-select"]').setValue('verb-alpha-setrole')
    await group.get('form').trigger('submit')
    const go = () => wrapper.get('[data-test="dialog-confirm"]').element as HTMLButtonElement
    expect(go().disabled).toBe(true)
    await wrapper.get('[data-test="dialog-arg-user"]').setValue('u-42')
    await wrapper.get('[data-test="dialog-arg-role"]').setValue('master')
    expect(go().disabled).toBe(true) // the server's name is not typed yet
    await wrapper.get('[data-test="dialog-name"]').setValue('alpha-tes')
    expect(go().disabled).toBe(true)
    await wrapper.get('[data-test="dialog-name"]').setValue('alpha-test')
    expect(go().disabled).toBe(false)
    await wrapper.get('[data-test="dialog-confirm"]').trigger('click')
    await flushPromises()
    expect(posts(asked, `${P}/commands`)).toEqual([
      {
        verb: 'verb',
        args: { name: 'setrole', pairs: ['user=u-42', 'role=master'], confirm: 'alpha-test' },
        confirmed: true,
      },
    ])
    // the pair: not destructive -- no name asked, no `confirm`
    const known = { server: head('test'), buttons: [button('verb', 'ask')], verbs: FACT.verbs }
    const stats = commandActs(known as unknown as Known).find((a) => a.id.endsWith('stats'))
    expect(stats?.dialog.typeName).toBeUndefined()
    expect(stats?.dialog.args(null, '', {})).toEqual({ name: 'stats', pairs: [] })
    // on prod: the prod command, and the window warns
    const prod = commandActs({ ...known, server: head('prod') } as unknown as Known)
    expect(prod.map((a) => a.id)).toEqual(['verb-alpha-cleanup', 'verb-alpha-stats'])
    expect(prod[0]?.dialog.warn).not.toBeNull()
    // the pair: no button `verb` of the API -- no commands
    expect(commandActs({ ...known, buttons: [] } as unknown as Known)).toEqual([])
  })

  it('test_probe_DM_323_the_fields_of_the_version_in_the_passport', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keysPage)
    // What the version declares and the passport lacks: empty, "Set"; what it
    // does not read: marked, "Remove" (asked in a window). Changed by DM-328
    // (Р1): in the cards of the server's page.
    expect(wanted(passport(), FACT).map((w) => w.path.join('.'))).toEqual([
      'domains.auth',
      'options.login',
      'params.alpha.TIMEZONE',
    ])
    expect([...unread(passport(), FACT)]).toEqual([
      'params.comms.MAIL_DOMAIN',
      'asked.comms.MAILGUN_API_KEY',
    ])
    const { wrapper, asked } = await keysPage()
    // changed by DM-380, by the dispatcher's word 23.12: `main` is a branch,
    // and the page, opening, reads it anew -- asked `fresh`
    expect(posts(asked, `${P}/declared`)).toEqual([{ ref: 'main', fresh: true }])
    const box = wrapper
    expect(box.find('[data-test="wanted-domains.auth"]').exists()).toBe(true)
    // changed by DM-328 (Р1): the secret's own row in its card is marked
    expect(
      box.find('[data-test="secret-comms.MAILGUN_API_KEY"] [data-test="unread-mark"]').exists(),
    ).toBe(true)
    await wrapper.get('[data-test="set-params.alpha.TIMEZONE"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="param-fixed"]').text()).toBe('params.alpha.TIMEZONE')
    await wrapper.get('[data-test="param-value"]').setValue('Europe/Berlin')
    await wrapper.get('[data-test="param-form"]').trigger('submit')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['params', 'alpha', 'TIMEZONE'], value: 'Europe/Berlin', new: true },
    ])
    await wrapper.get('[data-test="remove-asked.comms.MAILGUN_API_KEY"]').trigger('click')
    expect(posts(asked, `${P}/passport/remove`)).toEqual([]) // asked first
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(posts(asked, `${P}/passport/remove`)).toEqual([
      { base: 7, path: ['asked', 'comms', 'MAILGUN_API_KEY'] },
    ])
    // the pair: being read -- said so, nothing to set
    const later = await keysPage({
      [`POST ${P}/declared`]: { ref: 'main', state: 'reading', fact: null, run_id: null },
    })
    expect(later.wrapper.get('[data-test="declared-reading"]').text()).toContain(
      'Reading the fields of main',
    )
    expect(later.wrapper.find('[data-test^="wanted-"]').exists()).toBe(false)
  })

  it('test_probe_DM_323_every_input_is_a_window', () => {
    // Every form, input, text area and select of the screens is in a window
    // in the middle of the screen (ModalWindow, or a window of its own), but
    // what is named here with its reason.
    const allowed: Record<string, string> = {
      'views/AddServerView.vue': 'the page of a new server is a form itself',
      'views/AdminsView.vue': 'a table of switches, each change one click',
      'views/PeopleView.vue': 'a choice of the project shown, no value typed',
      'components/SecretsBox.vue': 'used inside windows and the new server page alone',
      // changed by FIX DM-344 (the approved mock-up): the search in the logs
      // and the choice of the product's command stand in their cards
      'components/LogSearch.vue': 'the card "Search in logs" is its form; the answer is a window',
      // changed by DM-249: the block of the admins' page -- who may connect
      // an AI assistant
      'components/McpGrants.vue': 'a list of switches, each change one click',
      'views/ServerView.vue': 'the choice of a product command; its arguments are a window',
    }
    // Changed by DM-235, by the dispatcher's word 26.12: the repositories of
    // a project -- one name typed beside its list, on the page (the owner's
    // picture); exactly the form and the field of that block, and no other
    // tag of the page outside a window
    const exactly: Record<string, string[]> = {
      'views/ProjectView.vue': ['views/ProjectView.vue: form', 'views/ProjectView.vue: input'],
    }
    const found = vueFiles(SRC).flatMap((path) =>
      outside(readFileSync(path, 'utf-8')).map((tag) => `${relative(SRC, path)}: ${tag}`),
    )
    const fileOf = (hit: string) => hit.split(':')[0]!
    expect(found.filter((hit) => !(fileOf(hit) in allowed) && !(fileOf(hit) in exactly))).toEqual(
      [],
    )
    for (const [file, tags] of Object.entries(exactly)) {
      expect(found.filter((hit) => fileOf(hit) === file)).toEqual(tags)
    }
    // SecretsBox is used in a window or on the new server's page alone
    for (const path of vueFiles(SRC)) {
      const name = relative(SRC, path)
      if (name === 'views/AddServerView.vue') continue
      const uses = within(readFileSync(path, 'utf-8'), 'SecretsBox')
      expect(uses.every(Boolean), name).toBe(true)
    }
    // the pair: a form outside a window is found, one inside is not
    expect(outside('<template><div><form><input /></form></div></template>')).toEqual([
      'form',
      'input',
    ])
    expect(
      outside('<template><ModalWindow title="x"><form><input /></form></ModalWindow></template>'),
    ).toEqual([])
  })

  it('test_probe_DM_323_copy_for_ai_has_no_secret', async () => {
    // "Copy for AI" takes the API's text whole and puts it on the clipboard;
    // a clipboard that refuses -- the text in a window, to copy by hand.
    const TEXT = '# Server alpha-test\n## Passport\n    TOKEN: SECRET\n'
    const write = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: write },
      configurable: true,
    })
    // changed by FIX DM-344: the button is a tile of the group "Server" of
    // "Do something" -- there with a command of that group (see the probe
    // that fails below: without one the tile is not on the page)
    const ai = {
      [`GET ${P}/ai`]: () => new Response(TEXT, { status: 200 }),
      [`GET ${P}/verbs`]: [button('doctor')],
    }
    const { wrapper } = await card(head(), ai)
    await wrapper.get('[data-test="copy-ai"]').trigger('click')
    await flushPromises()
    expect(write).toHaveBeenCalledWith(TEXT)
    const refused = vi.fn(async () => {
      throw new Error('no clipboard')
    })
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: refused },
      configurable: true,
    })
    const again = await card(head(), ai)
    await again.wrapper.get('[data-test="copy-ai"]').trigger('click')
    await flushPromises()
    expect(again.wrapper.get('[data-test="ai-text"]').text()).toBe(TEXT.trim())
  })

  // FIX DM-344, a loss found by the probes: "Copy for AI" is drawn inside the
  // group "Server" alone, so a person with no command of that group has no
  // way to it. Recorded as failing until the page gives the tile by itself.
  it('copy for AI is on the page of a person with no command of the server', async () => {
    const { wrapper } = await card(head(), { [`GET ${P}/verbs`]: [] })
    expect(wrapper.find('[data-test="copy-ai"]').exists()).toBe(true)
  })

  it('test_probe_DM_323_a_spaced_secret_is_kept_and_warned', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keysPage)
    // A value with a space, a tab or a line break: warned in its window and on
    // the page, sent as typed -- never refused. Changed by DM-328 (Р1): the
    // secret in the card of its stack.
    expect([spaced('a b'), spaced('a\tb'), spaced('a\nb'), spaced('ab'), spaced(null)]).toEqual([
      true,
      true,
      true,
      false,
      false,
    ])
    const glued = passport({
      secrets: [
        {
          stack: 'comms',
          key: 'TELEGRAM_BOT_TOKEN',
          state: 'set',
          value: 'token-0123 SUPPORT_LANGUAGE=en',
        },
      ],
    })
    const { wrapper, asked } = await keysPage({ [`GET ${P}/passport`]: glued })
    expect(
      wrapper
        .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="spaced"]')
        .attributes('data-test'),
    ).toBe('spaced')
    await wrapper
      .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
      .trigger('click')
    const window = () => wrapper.get('[data-test="secret-window"]')
    await window().get('[data-test="secret-value"]').setValue('new token')
    expect(window().find('[data-test="spaced"]').exists()).toBe(true)
    await window().get('[data-test="secret-value"]').setValue('new-token')
    expect(window().find('[data-test="spaced"]').exists()).toBe(false)
    await window().get('[data-test="secret-value"]').setValue('new token')
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', value: 'new token' },
    ])
  })

  it('test_probe_DM_323_one_truth_after_an_update', async () => {
    // A run that changes what runs ended after the box's last measure: the
    // components say "updating", not the versions measured before it; the
    // machine's version is the heartbeat's.
    const components = {
      machine: { version: '0.1.21' },
      product: {
        stack: 'shop',
        release: 'v1.1.0',
        ref: 'v1.1.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      brand: [],
      services: [],
    }
    const updating = head('test', {
      components,
      stale: { until: '2026-12-16T11:00:00Z', verb: 'update' },
    })
    // changed by FIX DM-344: the components are the folds of "Inside the
    // box"; "updating…" stands in the fold's note, where the version does
    const { wrapper } = await card(updating)
    const product = wrapper.get('[data-test="comp-shop"]')
    expect(product.get('[data-test="note-shop"]').text()).toContain('updating…')
    expect(product.text()).not.toContain('v1.1.0')
    const machine = wrapper.get('[data-test="comp-server"]')
    expect(machine.text()).toContain('0.1.27') // the heartbeat's
    expect(machine.text()).not.toContain('0.1.21')
    // the pair: fresh data -- the versions
    const fresh = await card(head('test', { components, stale: null }))
    expect(fresh.wrapper.get('[data-test="comp-shop"]').text()).toContain('v1.1.0')
    // a machine's update: the machine's row alone
    const machineUp = await card(
      head('test', { components, stale: { until: '2026-12-16T11:00:00Z', verb: 'self-update' } }),
    )
    expect(machineUp.wrapper.get('[data-test="note-server"]').text()).toContain('updating…')
    expect(machineUp.wrapper.get('[data-test="comp-shop"]').text()).toContain('v1.1.0')
  })

  it('test_probe_DM_323_was_and_will_be_before_save', async () => {
    const CHECK = `POST ${P}/passport/file/check`
    const { wrapper } = await passportPage({
      [CHECK]: {
        problems: [],
        secrets: [],
        known: ['comms.TELEGRAM_BOT_TOKEN'],
        name: 'alpha-test',
        role: 'test',
        domains: {},
        fields: [{ path: 'product.ref', panel: 'main', store: 'v1.2.0' }],
        secret_changes: [{ path: 'comms.MAIL_RELAY_TOKEN', change: 'added' }],
      },
    })
    await wrapper.get('[data-test="replace-passport"]').trigger('click')
    const file = new File(['schema: 1\n'], 'passport.yaml')
    await wrapper
      .get('[data-test="replace-drop"]')
      .trigger('drop', { dataTransfer: { files: [file] } })
    await flushPromises()
    const rows = wrapper.get('[data-test="replace-diff"]').findAll('tbody tr')
    expect(rows.map((r) => r.findAll('td').map((td) => td.text()))).toEqual([
      ['product.ref', 'main', 'v1.2.0'],
      ['comms.MAIL_RELAY_TOKEN', 'added'],
    ])
    expect(wrapper.find('[data-test="replace-same"]').exists()).toBe(false)
  })

  it('test_probe_DM_323_checks_switch_policies', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keysPage)
    // changed by DM-328 (Р1): the checks are switches of the card "Server"
    const { wrapper, asked } = await keysPage()
    const checks = wrapper.get('[data-test="checks"]')
    expect(checks.get('[data-test="check-os"]').text()).toContain('off')
    await wrapper.get('[data-test="switch-dns"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="switch-os"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: 7, path: ['policies', 'checks', 'dns'], value: 'off' },
      { base: 7, path: ['policies', 'checks', 'os'], value: 'on' },
    ])
    // the card names the checks turned off; none -- no line
    const off = await card(head('test', { checks_off: ['dns', 'os'] }))
    expect(off.wrapper.get('[data-test="checks-off"]').text()).toContain('dns, os')
    const on = await card(head('test', { checks_off: [] }))
    expect(on.wrapper.find('[data-test="checks-off"]').exists()).toBe(false)
  })

  it('test_probe_DM_323_brand_alone', async () => {
    // The brand's "↑": the window shows the brand's rows alone and queues
    // `update brand` -- nothing else.
    const components = {
      machine: { version: '0.1.27' },
      product: {
        stack: 'shop',
        release: 'v1.1.0',
        ref: 'v1.1.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      brand: [
        {
          slot: 'skin',
          repo: 'git@github.com:o/brand.git',
          ref: 'main',
          kind: 'branch',
          release: 'fedcba987654',
          remote: {
            head: { commit: '0123456789ab', committed_at: '2026-12-16T09:00:00Z' },
            tags: [],
          },
        },
      ],
      services: [],
    }
    const changes = {
      version: 8,
      applied: 7,
      state: 'applied',
      changes: [{ component: 'product', now: 'v1.1.0', will: 'v1.2.0' }],
    }
    const { wrapper, asked } = await card(head('prod', { components }), {
      [`GET ${P}/passport/changes`]: changes,
    })
    // changed by FIX DM-344: the packages' Update is their tile's button; the
    // window's rows are `change-<component>`
    await wrapper.get('[data-test="tile-update-packages"]').trigger('click')
    await flushPromises()
    const rows = wrapper.get('[data-test="apply-changes"]').findAll('[data-test^="change-"]')
    expect(rows.map((r) => r.attributes('data-test'))).toEqual(['change-brand skin'])
    await wrapper.get('[data-test="apply-on-server"]').trigger('click')
    await flushPromises()
    expect(posts(asked, `${P}/commands`)).toEqual([
      { verb: 'update', args: { component: 'brand' }, confirmed: true },
    ])
    expect(posts(asked, `${P}/passport/apply`)).toEqual([])
  })

  it('test_probe_DM_323_the_rest_of_the_list', async () => {
    // changed by DM-344 (Р1, п.3, п.4): the keys -- the passport's tab; the update -- its window
    // Keys as they are; "needs attention" says what; "Back up now"; the Panel
    // restarting is a line, not a broken page; the product's "↑" offers the
    // repository's tags now.
    const shownKeys = await keysPage() // changed by DM-328 (Р1): the server's page
    expect(shownKeys.wrapper.get('[data-test="field-product.ref"] code').text()).toBe('product.ref')
    const projects = await page(ProjectsView, {}, me(), {
      'GET /api/v1/projects': [
        {
          id: 'pa',
          slug: 'alpha',
          name: 'Alpha',
          kind: 'product',
          repo: 'git@github.com:o/a.git',
          archived_at: null,
        },
      ],
      'GET /api/v1/servers': [
        head('test', { reasons: ['service-unhealthy', 'machine-behind'] }),
        head('prod', { id: 's2', name: 'alpha-prod', reasons: ['machine-behind'] }),
      ],
    })
    const said = projects.wrapper.get('[data-test="attention-alpha-test"]').text()
    expect(said).toContain('alpha-test')
    expect(projects.wrapper.find('[data-test="attention-alpha-prod"]').exists()).toBe(false)
    // the Panel restarting: after the head was read, the API away is a line
    let away = false
    const restarting = await card(head(), {
      [`GET ${P}`]: () =>
        away ? new Response('', { status: 502 }) : new Response(JSON.stringify(head())),
    })
    away = true
    await (
      restarting.wrapper.vm as unknown as { $: { setupState: { load: () => Promise<void> } } }
    ).$.setupState.load()
    await flushPromises()
    expect(restarting.wrapper.get('[data-test="restarting"]').text()).toBe(
      'The Panel is restarting — back in a minute.',
    )
    expect(restarting.wrapper.find('[data-test="api-error"]').exists()).toBe(false)
    // the product's "↑" on prod: the repository's tags now
    const components = {
      machine: { version: '0.1.27' },
      product: {
        stack: 'shop',
        release: 'v1.1.0',
        ref: 'v1.1.0',
        kind: 'tag',
        remote: { tags: [{ tag: 'v1.1.0', commit: 'a', tagged_at: '2026-12-01T00:00:00Z' }] },
      },
      brand: [],
      services: [],
    }
    const prod = await card(head('prod', { components }), {
      [`GET ${P}/tags`]: { tags: ['v1.2.1', 'v1.1.0'], live: true, said: null },
    })
    await prod.wrapper.get('[data-test="button-update-shop"]').trigger('click')
    await flushPromises()
    // changed by DM-344 (п.4): the window of the update -- the newest of the
    // repository's tags now chosen, the one that runs said so
    const choices = prod.wrapper
      .findAll('[data-test^="version-"]')
      .map((c) => `${c.attributes('data-test')} ${c.find('b').text()}`)
    expect(choices).toEqual(['version-newest v1.2.1', 'version-current v1.1.0'])
  })
})

// --- the walk of the templates ---------------------------------------------

function vueFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return vueFiles(path)
    return path.endsWith('.vue') ? [path] : []
  })
}

const INPUTS = new Set(['form', 'input', 'textarea', 'select'])
const WINDOWS = new Set(['ModalWindow'])

function template(source: string): ElementNode | null {
  const start = source.indexOf('<template>')
  const end = source.lastIndexOf('</template>')
  if (start < 0 || end < 0) return null
  const root = baseParse(source.slice(start, end + '</template>'.length))
  const found = root.children.find(
    (node): node is ElementNode => node.type === NodeTypes.ELEMENT && node.tag === 'template',
  )
  return found ?? null
}

function attr(node: ElementNode, name: string): string | null {
  for (const prop of node.props) {
    if (prop.type === NodeTypes.ATTRIBUTE && prop.name === name) return prop.value?.content ?? ''
  }
  return null
}

// A window of its own: the veil and the dialog it holds (ActionDialog,
// ApplyWindow, ModalWindow).
function isWindow(node: ElementNode): boolean {
  return (
    WINDOWS.has(node.tag) ||
    (attr(node, 'role') === 'dialog' && attr(node, 'aria-modal') === 'true')
  )
}

function walk(
  nodes: TemplateChildNode[],
  inWindow: boolean,
  hit: (n: ElementNode, w: boolean) => void,
): void {
  for (const node of nodes) {
    if (node.type !== NodeTypes.ELEMENT) continue
    const here = inWindow || isWindow(node)
    hit(node, here)
    walk(node.children, here, hit)
  }
}

// The inputs of a component's template outside any window; a hidden picker
// of a file is no input a person types in.
function outside(source: string): string[] {
  const root = template(source)
  if (root === null) return []
  const found: string[] = []
  walk(root.children, false, (node, inWindow) => {
    if (!INPUTS.has(node.tag) || inWindow) return
    if (
      node.tag === 'input' &&
      (attr(node, 'type') === 'hidden' || attr(node, 'type') === 'file')
    ) {
      return
    }
    found.push(node.tag)
  })
  return found
}

// For each use of `tag` in a template: whether it is inside a window.
function within(source: string, tag: string): boolean[] {
  const root = template(source)
  if (root === null) return []
  const found: boolean[] = []
  walk(root.children, false, (node, inWindow) => {
    if (node.tag === tag) found.push(inWindow)
  })
  return found
}
