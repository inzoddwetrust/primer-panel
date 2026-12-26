import { BUILT_IN } from '../texts'
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import PassportView from './PassportTab.vue'
import ServerView from '../views/ServerView.vue'
import { page } from '../testing'
import type { Me } from '../stores/me'

// The passport as the API gives it, written out: the secrets by name and
// state (DM-158; changed by DM-310: with their values, in the open). Changed by DM-246: from the Panel's base --
// its version is what an edit is asked on; the copy in GitHub beside it.
const BASE = 7
const NEXT = 8
const KEY = 'age1panelkeyofthespecs'
const SECRET = 'typed-secret-of-the-spec-0001'

function ready(state: 'ready' | 'invalid' = 'ready') {
  return {
    state,
    base: BASE,
    version: 7,
    fields: [
      { path: ['domains', 'frontend'], value: 'test.alpha.example' },
      { path: ['policies', 'gc', 'keep_releases'], value: 2 },
      { path: ['policies', 'backup', 'enabled'], value: false },
      { path: ['languages'], value: ['ru', 'en'] },
    ],
    secrets: [
      { stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', state: 'set' },
      { stack: 'comms', key: 'MAILGUN_API_KEY', state: 'switched_off' },
    ],
    tls: [{ key: 'cert', state: 'set' }],
    rules: [{ path: ['policies', 'gc', 'keep_releases'], rule: 'keep_releases' }],
    problems: state === 'invalid' ? ['policies.gc.keep_releases [greater_than_equal]'] : [],
    apply: { version: 6, state: 'pending' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: KEY,
  }
}

function head(role: string) {
  return {
    id: 's1',
    name: 'alpha-test',
    role,
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: null,
    machine_version: null,
    machine_release: '0.1.10',
    verdict: null,
    stacks: null,
    health: null,
    ssl: null,
    measured_at: null,
    reasons: [],
  }
}

function me(permissions: string[], superadmin = false): Me {
  return {
    user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
    is_superadmin: superadmin,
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

const PASSPORT = 'GET /api/v1/servers/s1/passport'
const SERVER = 'GET /api/v1/servers/s1'
const FIELD = 'PUT /api/v1/servers/s1/passport/field'
const SECRET_PUT = 'PUT /api/v1/servers/s1/passport/secret'
const APPLY = 'POST /api/v1/servers/s1/passport/apply'

function refusal(status: number, errorClass: string, message: string) {
  return () => new Response(JSON.stringify({ error: { class: errorClass, message } }), { status })
}

async function open(answers: Record<string, unknown>, who: Me = me(['passport'])) {
  return page(PassportView, { serverId: 's1' }, who, { [SERVER]: head('test'), ...answers })
}

// Changed by DM-328 (Р1, the dispatcher's answer 20.12): a key of the
// passport is edited on the server's page, in the card of its component --
// the specs of the keys read that page.
const CHANGES = 'GET /api/v1/servers/s1/passport/changes'
// Changed by DM-344 (Р1, п.3): the keys are the passport's tab of that page.
async function keys(answers: Record<string, unknown>, who: Me = me(['passport'])) {
  return page(
    ServerView,
    { serverId: 's1' },
    who,
    {
      [SERVER]: head('test'),
      'GET /api/v1/servers/s1/runs': [],
      'GET /api/v1/servers/s1/verbs': [],
      [CHANGES]: { version: 7, applied: 6, state: 'pending', changes: [], running: null },
      ...answers,
    },
    '/servers/s1?tab=passport',
  )
}

describe('a passport replaced, and the secrets the machine lacked (DM-244)', () => {
  const CHECK = 'POST /api/v1/servers/s1/passport/file/check'
  const REPLACE = 'PUT /api/v1/servers/s1/passport/file'

  it('asks only the new secrets, says the known, saves with every new one typed', async () => {
    const { wrapper, asked } = await open({
      [PASSPORT]: ready(),
      [CHECK]: {
        problems: [],
        secrets: ['comms.ZOOM_SECRET'],
        known: ['comms.TELEGRAM_BOT_TOKEN'],
        name: 'alpha-test',
        role: 'test',
        domains: { frontend: 'test.alpha.example' },
      },
      [REPLACE]: { version: 8 },
    })
    await wrapper.get('[data-test="replace-passport"]').trigger('click')
    const file = new File(['schema: 1\n'], 'passport.yaml')
    await wrapper
      .get('[data-test="replace-drop"]')
      .trigger('drop', { dataTransfer: { files: [file] } })
    await flushPromises()
    expect(wrapper.find('[data-test="known-comms.TELEGRAM_BOT_TOKEN"]').exists()).toBe(true)
    // DM-244, the customer's comfort: the new passport said in one line, no frame
    expect(wrapper.get('[data-test="replace-added-what"]').text()).toBe(
      'alpha-test · test · test.alpha.example',
    )
    expect(wrapper.find('[data-test="replace-drop"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="ask-comms.TELEGRAM_BOT_TOKEN"]').exists()).toBe(false)
    const save = () => wrapper.get('[data-test="replace-save"]').element as HTMLButtonElement
    expect(save().disabled).toBe(true)
    // changed by DM-235: the field of a secret is one line that grows (a textarea)
    await wrapper
      .get('[data-test="ask-comms.ZOOM_SECRET"] textarea')
      .setValue('typed-zoom-0123456789')
    expect(save().disabled).toBe(false)
    await wrapper.get('[data-test="replace-save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { passport: 'schema: 1\n', secrets: { 'comms.ZOOM_SECRET': 'typed-zoom-0123456789' } },
    ])
    expect(wrapper.find('[data-test="replace-box"]').exists()).toBe(false)
  })

  it('asks what the machine found missing, each saved on the commit of the last', async () => {
    const { wrapper, asked } = await open({
      [PASSPORT]: { ...ready(), missing: ['comms.ZOOM_SECRET', 'comms.ZOOM_KEY'] },
      [SECRET_PUT]: { version: 8 },
    })
    // changed by DM-323: the page says it, the window takes the values
    expect(wrapper.get('[data-test="missing-note"]').text()).toContain(
      BUILT_IN.en?.passport.missing_title,
    )
    expect(wrapper.find('[data-test="missing"]').exists()).toBe(false)
    await wrapper.get('[data-test="missing-open"]').trigger('click')
    expect(wrapper.get('[data-test="missing"]').attributes('role')).toBe('dialog')
    // changed by DM-235: the field of a secret is one line that grows (a textarea)
    await wrapper.get('[data-test="ask-comms.ZOOM_SECRET"] textarea').setValue('z'.repeat(20))
    await wrapper.get('[data-test="ask-comms.ZOOM_KEY"] textarea').setValue('k'.repeat(20))
    await wrapper.get('[data-test="missing-save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: BASE, stack: 'comms', key: 'ZOOM_SECRET', value: 'z'.repeat(20) },
      { base: 8, stack: 'comms', key: 'ZOOM_KEY', value: 'k'.repeat(20) },
    ])
  })

  it('offers no replacement to one who may not edit the passport', async () => {
    const { wrapper } = await open({ [PASSPORT]: ready() }, me([]))
    expect(wrapper.find('[data-test="replace-passport"]').exists()).toBe(false)
  })
})

describe('a new parameter (DM-268)', () => {
  // changed by DM-328 (Р1): on the server's page, "Server" -- any stack
  const FIELD = 'PUT /api/v1/servers/s1/passport/field'
  const withParams = () => ({
    ...ready(),
    fields: [...ready().fields, { path: ['params', 'dep-a', 'OPT_A'], value: 'a' }],
  })

  it('is closed until asked; a stack of the passport or another; sent as new', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper, asked } = await keys({ [PASSPORT]: withParams(), [FIELD]: { version: NEXT } })
    expect(wrapper.find('[data-test="param-form"]').exists()).toBe(false)
    await wrapper.get('[data-test="new-param"]').trigger('click')
    const stacks = wrapper.findAll('[data-test="param-stack"] option').map((o) => o.text())
    expect(stacks.slice(0, 2)).toEqual(['comms', 'dep-a'])
    await wrapper.get('[data-test="param-stack"]').setValue('dep-a')
    await wrapper.get('[data-test="param-key"]').setValue('OPT_X')
    await wrapper.get('[data-test="param-value"]').setValue('8708750417')
    await wrapper.get('[data-test="param-save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: BASE, path: ['params', 'dep-a', 'OPT_X'], value: '8708750417', new: true },
    ])
    expect(wrapper.find('[data-test="param-form"]').exists()).toBe(false)
  })

  it('takes another stack typed; a key the stack has is no new one', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper, asked } = await keys({ [PASSPORT]: withParams(), [FIELD]: { version: NEXT } })
    await wrapper.get('[data-test="new-param"]').trigger('click')
    await wrapper.get('[data-test="param-stack"]').setValue('dep-a')
    await wrapper.get('[data-test="param-key"]').setValue('OPT_A')
    await wrapper.get('[data-test="param-value"]').setValue('b')
    expect(wrapper.find('[data-test="param-taken"]').exists()).toBe(true)
    const save = () => wrapper.get('[data-test="param-save"]').element as HTMLButtonElement
    expect(save().disabled).toBe(true)
    await wrapper.get('[data-test="param-stack"]').setValue('')
    await wrapper.get('[data-test="param-stack-other"]').setValue('dep-b')
    expect(save().disabled).toBe(false)
    await wrapper.get('[data-test="param-save"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: BASE, path: ['params', 'dep-b', 'OPT_A'], value: 'b', new: true },
    ])
  })

  it('says a refusal under the form and keeps what was typed', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper } = await keys({
      [PASSPORT]: withParams(),
      [FIELD]: () =>
        new Response(
          JSON.stringify({
            error: {
              class: 'invalid',
              message: 'the passport is refused: params.dep-a.OPT_X [string_type]',
            },
          }),
          { status: 422 },
        ),
    })
    await wrapper.get('[data-test="new-param"]').trigger('click')
    await wrapper.get('[data-test="param-stack"]').setValue('dep-a')
    await wrapper.get('[data-test="param-key"]').setValue('OPT_X')
    await wrapper.get('[data-test="param-value"]').setValue('v')
    await wrapper.get('[data-test="param-save"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="param-rules"]').text()).toContain('params.dep-a.OPT_X')
    expect((wrapper.get('[data-test="param-value"]').element as HTMLInputElement).value).toBe('v')
    expect((wrapper.get('[data-test="param-key"]').element as HTMLInputElement).value).toBe('OPT_X')
  })

  it('is no button of one who may not edit the passport', async () => {
    const { wrapper } = await keys({ [PASSPORT]: ready() }, me([]))
    expect(wrapper.find('[data-test="new-param"]').exists()).toBe(false)
  })
})

describe('the page of a passport', () => {
  it('shows the fields, the rules and the secrets by name and state', async () => {
    const page_ = await open({ [PASSPORT]: ready() })
    // changed by DM-246: the version and the copy in GitHub, one line
    expect(page_.wrapper.get('[data-test="copy"]').text()).toBe(
      'version 7 · copy in GitHub primer-ops — version 7',
    )
    expect(page_.wrapper.find('[data-test="problems"]').exists()).toBe(false)
    // changed by DM-328 (Р1): the keys -- in the cards of the server's page
    // changed by DM-344 (Р2): what is not applied -- the strip of the page
    // over its tabs, "N changes not applied · Apply", not a line of the tab
    const { wrapper } = await keys({ [PASSPORT]: ready() })
    expect(wrapper.get('[data-test="apply-bar"]').text()).toContain('1 change not applied')
    expect(wrapper.get('[data-test="field-domains.frontend"]').text()).toContain(
      'test.alpha.example',
    )
    expect(
      wrapper.get('[data-test="field-policies.gc.keep_releases"] [data-test="rule"]').text(),
    ).toContain('previous release')
    expect(wrapper.get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"]').text()).toContain('set')
    expect(wrapper.get('[data-test="secret-comms.MAILGUN_API_KEY"]').text()).toContain(
      'switched off',
    )
    expect(wrapper.get('[data-test="tls-cert"]').text()).toContain('set')
  })

  it('shows what the machine refuses, and the page still edits', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper } = await open({ [PASSPORT]: ready('invalid') })
    expect(wrapper.get('[data-test="problems"]').text()).toContain('policies.gc.keep_releases')
    // changed by DM-328 (Р1): the keys are edited on the server's page
    const card = await keys({ [PASSPORT]: ready('invalid') })
    expect(card.wrapper.findAll('[data-test="edit"]').length).toBe(4)
  })

  it('says a copy behind, its words and its next try; a store button (DM-246)', async () => {
    const behind = {
      ...ready(),
      version: 8,
      copy: {
        version: 7,
        behind: true,
        error: 'git push: ssh.github.com: connection timed out',
        next_at: '2026-12-02T22:41:00Z',
      },
    }
    const { wrapper } = await open({ [PASSPORT]: behind })
    const line = wrapper.get('[data-test="copy"]').text()
    expect(line).toContain('the copy in GitHub primer-ops is behind: version 7')
    expect(line).toContain('connection timed out')
    expect(wrapper.get('[data-test="store-open"]').text()).toBe('Refresh from GitHub primer-ops')
  })

  it('shows the difference with GitHub without a secret, and takes it on the word (DM-246)', async () => {
    const STORE = 'GET /api/v1/servers/s1/passport/store'
    const TAKE = 'POST /api/v1/servers/s1/passport/store'
    const { wrapper, asked } = await open({
      [PASSPORT]: ready(),
      [STORE]: {
        base: 7,
        store_version: 8,
        same: false,
        fields: [{ path: 'domains.frontend', panel: 'old.example', store: 'new.example' }],
        secrets: [{ path: 'asked.comms.TELEGRAM_BOT_TOKEN', change: 'changed' }],
      },
      [TAKE]: { version: 8 },
    })
    await wrapper.get('[data-test="store-open"]').trigger('click')
    await flushPromises()
    const diff = wrapper.get('[data-test="store-diff"]').text()
    expect(diff).toContain('old.example')
    expect(diff).toContain('new.example')
    expect(diff).toContain('asked.comms.TELEGRAM_BOT_TOKEN')
    expect(diff).toContain('changed')
    expect(wrapper.get('[data-test="store-versions"]').text()).toBe(
      'GitHub primer-ops holds version 8. The Panel — version 7.',
    )
    await wrapper.get('[data-test="store-take"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([{ base: 7 }])
    expect(wrapper.find('[data-test="store-box"]').exists()).toBe(false)
  })

  it('changes the role, the owner alone; a refusal said by the machine rules (DM-252)', async () => {
    const ROLE = 'POST /api/v1/servers/s1/role'
    const owner = me(['passport'], true)
    const { wrapper, asked } = await open(
      {
        [PASSPORT]: ready(),
        [ROLE]: () =>
          new Response(
            JSON.stringify({
              error: {
                class: 'invalid',
                message: 'the passport is refused as prod: product.ref [R4.ref-tag]',
              },
            }),
            { status: 422 },
          ),
      },
      owner,
    )
    await wrapper.get('[data-test="role-open"]').trigger('click')
    expect(wrapper.get('[data-test="role-from-to"]').text()).toBe('Now: test. Will be: production.')
    await wrapper.get('[data-test="role-go"]').trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      { role: 'prod', base: BASE },
    ])
    expect(wrapper.get('[data-test="role-rules"]').text()).toContain('product.ref: passport rule 4')
    // no owner -- no button
    const plain = await open({ [PASSPORT]: ready() })
    expect(plain.wrapper.find('[data-test="role-open"]').exists()).toBe(false)
  })

  it.each([
    // changed by DM-246: the passport is the Panel's -- none, one whose move
    // from GitHub failed, one whose secrets the Panel's key does not open
    [{ state: 'absent', panel_key: KEY, store: 'primer-ops' }, 'state-absent', 'primer-ops'],
    [
      {
        state: 'not-moved',
        said: 'sops: no key could decrypt',
        panel_key: KEY,
        store: 'primer-ops',
      },
      'state-not-moved',
      'sops: no key could decrypt',
    ],
    [{ state: 'unread', version: 5, panel_key: KEY }, 'state-unread', 'version 5'],
  ])('a state without fields: %o', async (answer, test, said) => {
    const { wrapper } = await open({ [PASSPORT]: answer })
    expect(wrapper.get(`[data-test="${test}"]`).text()).toContain(said)
    for (const other of ['state-absent', 'state-not-moved', 'state-unread']) {
      if (other !== test) expect(wrapper.find(`[data-test="${other}"]`).exists()).toBe(false)
    }
    expect(wrapper.find('[data-test="fields"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="apply"]').exists()).toBe(false)
  })

  it('reads only, without `passport`; the superadmin edits', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    // changed by DM-328 (Р1): the keys on the server's page
    const reader = await keys({ [PASSPORT]: ready() }, me(['deploy_test']))
    // changed by DM-310: "apply" left the page for the server's card
    for (const control of ['edit', 'replace', 'new-secret']) {
      expect(reader.wrapper.find(`[data-test="${control}"]`).exists()).toBe(false)
    }
    const superadmin = await keys({ [PASSPORT]: ready() }, me([], true))
    expect(superadmin.wrapper.find('[data-test="edit"]').exists()).toBe(true)
  })

  it('sends a field back in its own JSON type, from the base it read', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper, asked } = await keys({
      [PASSPORT]: ready(),
      [FIELD]: { version: NEXT },
    })
    // changed by DM-221: the fields stand in the canvas' sections -- the field
    // is found by its path, not by its place; changed by DM-328 (Р1): on the
    // server's page, where a save reads again what applying changes
    const readings = () =>
      ['/api/v1/servers/s1/passport', '/api/v1/servers/s1/passport/changes'].map(
        (path) => asked.filter((call) => call.path === path).length,
      )
    const before = readings()
    await wrapper
      .get('[data-test="field-policies.gc.keep_releases"] [data-test="edit"]')
      .trigger('click')
    await wrapper.get('[data-test="field-text"]').setValue('1')
    await wrapper.get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    const put = asked.find((call) => call.method === 'PUT')
    expect(put?.body).toEqual({ base: BASE, path: ['policies', 'gc', 'keep_releases'], value: 1 })
    expect(readings()).toEqual([before[0]! + 1, before[1]! + 1])
  })

  it('sends nothing for a value that is not of its type', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    // changed by DM-328 (Р1): on the server's page, the field by its path
    const { wrapper, asked } = await keys({ [PASSPORT]: ready() })
    await wrapper.get('[data-test="field-languages"] [data-test="edit"]').trigger('click')
    await wrapper.get('[data-test="field-json"]').setValue('[ru')
    await wrapper.get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    expect(asked.some((call) => call.method === 'PUT')).toBe(false)
    expect(wrapper.get('[data-test="field-window"] [data-test="api-error"]').text()).toContain(
      'not valid',
    )
  })

  it('keeps a refusal of a stale base on the screen, and reads again on asking', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    // changed by DM-328 (Р1): on the server's page, "read again" in the window
    const { wrapper, asked } = await keys({
      [PASSPORT]: ready(),
      [FIELD]: refusal(409, 'conflict', 'the passport has changed since 1111: read it again'),
    })
    await wrapper.get('[data-test="field-domains.frontend"] [data-test="edit"]').trigger('click')
    await wrapper.get('[data-test="field-text"]').setValue('new.alpha.example')
    await wrapper.get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="field-window"] [data-test="api-error"]').text()).toContain(
      'has changed',
    )
    const readings = () =>
      asked.filter((call) => call.path === '/api/v1/servers/s1/passport').length
    const refused = readings()
    await flushPromises()
    expect(readings()).toBe(refused) // no reading after a refusal
    await wrapper.get('[data-test="reread"]').trigger('click')
    await flushPromises()
    expect(readings()).toBe(refused + 1)
  })
})

describe('a secret on the page', () => {
  // changed by DM-328 (Р1): in the card of its stack on the server's page; a
  // secret's button by its row, the TLS -- "Server" -- first now
  it('is typed in plain text and never filled in', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    // changed by DM-244, the customer's comfort: no masking while typed; the
    // value kept is never shown -- the field opens empty
    const { wrapper } = await keys({ [PASSPORT]: ready() })
    await wrapper
      .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
      .trigger('click')
    const input = wrapper.get('[data-test="secret-value"]')
    // changed by DM-235: one line that grows, a textarea -- plain text, never
    // a password field
    expect(input.element.tagName).toBe('TEXTAREA')
    expect(input.attributes('autocomplete')).toBe('off')
    expect((input.element as HTMLInputElement).value).toBe('')
  })

  it.each([
    ['it is saved', { version: NEXT }],
    ['it is refused', refusal(422, 'invalid', 'the passport is refused: asked.comms.K [x]')],
  ])('leaves the page with its request when %s', async (_case, answer) => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper, asked } = await keys({ [PASSPORT]: ready(), [SECRET_PUT]: answer })
    await wrapper
      .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
      .trigger('click')
    await wrapper.get('[data-test="secret-value"]').setValue(SECRET)
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    const put = asked.find((call) => call.method === 'PUT')
    expect(put?.body).toEqual({
      base: BASE,
      stack: 'comms',
      key: 'TELEGRAM_BOT_TOKEN',
      value: SECRET,
    })
    // changed by DM-246 (B3, the owner's word): a refused value stays where
    // it was typed -- in its field and the tab; a saved one is gone from the
    // page: the screen, its inputs, the state of its component
    if (_case === 'it is refused') {
      expect((wrapper.get('[data-test="secret-value"]').element as HTMLInputElement).value).toBe(
        SECRET,
      )
      return
    }
    expect(wrapper.html()).not.toContain(SECRET)
    const left = wrapper.find('[data-test="secret-value"]')
    if (left.exists()) expect((left.element as HTMLInputElement).value).toBe('')
    const state = (
      wrapper.vm as unknown as {
        $: { setupState: { passportEdit: { secret: { value: unknown } } } }
      }
    ).$.setupState
    expect(JSON.stringify(state.passportEdit.secret.value ?? null)).not.toContain(SECRET)
  })

  // changed by DM-323: "Set" on its row opens its window (no field on the row)
  it('asks an empty secret by "Set" in a window; the typed value outlives a reload (DM-246)', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    window.sessionStorage.clear()
    const withEmpty = {
      ...ready(),
      secrets: [
        { stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', state: 'set' },
        { stack: 'alpha', key: 'ZOOM_CLIENT_SECRET', state: 'empty' },
        { stack: 'comms', key: 'MAILGUN_API_KEY', state: 'switched_off' },
      ],
    }
    const first = await keys({ [PASSPORT]: withEmpty })
    const row = () => first.wrapper.get('[data-test="secret-alpha.ZOOM_CLIENT_SECRET"]')
    expect(row().find('[data-test="replace"]').exists()).toBe(false)
    expect(row().find('input').exists()).toBe(false)
    await row().get('[data-test="set-secret"]').trigger('click')
    expect(first.wrapper.get('[data-test="secret-window"] [data-test="window-title"]').text()).toBe(
      'alpha.ZOOM_CLIENT_SECRET',
    )
    await first.wrapper.get('[data-test="secret-value"]').setValue('typed-zoom-0123456789')
    first.wrapper.unmount()
    // a reload: the window holds what was typed
    const again = await keys({ [PASSPORT]: withEmpty, [SECRET_PUT]: { version: NEXT } })
    expect(again.wrapper.get('[data-test="secret-comms.MAILGUN_API_KEY"]').text()).toContain(
      'switched off',
    )
    await again.wrapper
      .get('[data-test="secret-alpha.ZOOM_CLIENT_SECRET"] [data-test="set-secret"]')
      .trigger('click')
    const field = again.wrapper.get('[data-test="secret-value"]')
    expect((field.element as HTMLInputElement).value).toBe('typed-zoom-0123456789')
    await again.wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    expect(again.asked.filter((a) => a.method === 'PUT').map((a) => a.body)).toEqual([
      { base: BASE, stack: 'alpha', key: 'ZOOM_CLIENT_SECRET', value: 'typed-zoom-0123456789' },
    ])
    expect(window.sessionStorage.length).toBe(0) // saved: the draft is gone
  })

  it('of tls goes by its key, a new one by its stack and key', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper, asked } = await keys({
      [PASSPORT]: ready(),
      [SECRET_PUT]: { version: NEXT },
    })
    // changed by DM-246: a switched-off secret has no "replace" -- the tls
    // cert's is the second
    await wrapper.get('[data-test="tls-cert"] [data-test="replace"]').trigger('click')
    expect(wrapper.get('[data-test="secret-value"]').element.tagName).toBe('TEXTAREA')
    await wrapper.get('[data-test="secret-value"]').setValue('-----BEGIN CERTIFICATE-----')
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    await wrapper.get('[data-test="new-secret"]').trigger('click')
    await wrapper.get('[data-test="stack"]').setValue('alpha')
    await wrapper.get('[data-test="key"]').setValue('GAMMA_JWT_SECRET')
    await wrapper.get('[data-test="secret-value"]').setValue('another-secret-of-the-spec')
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    const puts = asked.filter((call) => call.method === 'PUT').map((call) => call.body)
    expect(puts).toEqual([
      { base: BASE, tls: 'cert', value: '-----BEGIN CERTIFICATE-----' },
      { base: BASE, stack: 'alpha', key: 'GAMMA_JWT_SECRET', value: 'another-secret-of-the-spec' },
    ])
  })
})

// Changed by DM-310 (the dispatcher's Р4): "apply" is no button of this page
// -- a save says "Apply on the server →", the server's card with its window
// open; a passport not applied says the same.
describe('"apply" leaves the page (DM-310)', () => {
  it('is no button here; a save leads to the card’s window', async () => {
    const { wrapper } = await open({
      [PASSPORT]: ready(),
      [FIELD]: { version: NEXT },
      [APPLY]: { id: 'c1' },
    })
    expect(wrapper.find('[data-test="apply"]').exists()).toBe(false)
    // changed by DM-344 (Р2): pending -- the strip of the page over its tabs,
    // its Apply opening the window; no link of the tab's own
    expect(wrapper.find('[data-test="to-apply"]').exists()).toBe(false)
    // changed by DM-328 (Р1): a key is saved on the server's page -- its bar
    // "Apply on the server" is there, read again after the save
    const card = await keys({ [PASSPORT]: ready(), [FIELD]: { version: NEXT } })
    expect(card.wrapper.get('[data-test="apply-bar"] [data-test="apply-open"]').text()).toBe(
      'Apply',
    )
    await card.wrapper
      .get('[data-test="field-domains.frontend"] [data-test="edit"]')
      .trigger('click')
    await card.wrapper.get('[data-test="field-text"]').setValue('test2.alpha.example')
    await card.wrapper.get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    expect(card.wrapper.get('[data-test="apply-bar"]').text()).toContain(BUILT_IN.en?.apply.apply)
    expect(card.asked.filter((a) => a.path === '/api/v1/servers/s1/passport/changes').length).toBe(
      2,
    )
  })

  it('says nothing to apply when the server took the passport', async () => {
    const { wrapper } = await open({
      [PASSPORT]: { ...ready(), apply: { version: 7, state: 'applied' } },
    })
    expect(wrapper.find('[data-test="to-apply"]').exists()).toBe(false)
  })
})

// DM-310 (the owner's word 08.12, 09.12: secrets in the open): each value in
// sight with "Copy"; the parameters a section of their own; a long name wraps.
describe('secrets and parameters in sight (DM-310)', () => {
  const OPEN = {
    ...ready(),
    fields: [
      ...ready().fields,
      { path: ['params', 'alpha', 'A_VERY_LONG_PARAMETER_NAME_OF_THE_PRODUCT_0123'], value: 'p-1' },
    ],
    secrets: [
      { stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', state: 'set', value: 'tg-value-0001' },
      { stack: 'comms', key: 'MAILGUN_API_KEY', state: 'switched_off', value: null },
    ],
    tls: [{ key: 'cert', state: 'set', value: '-----BEGIN CERTIFICATE-----' }],
  }

  // changed by DM-328 (Р1): on the server's page, in the cards
  it('shows each secret’s value with "Copy", none said encrypted', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper } = await keys({ [PASSPORT]: OPEN })
    const token = wrapper.get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"]')
    expect(token.get('[data-test="secret-value-shown"]').text()).toBe('tg-value-0001')
    expect(token.find('[data-test="copy-secret"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="tls-cert"] [data-test="tls-value-shown"]').text()).toBe(
      '-----BEGIN CERTIFICATE-----',
    )
    // the pair: a secret with no value says its state
    expect(wrapper.get('[data-test="secret-comms.MAILGUN_API_KEY"]').text()).toContain(
      'switched off',
    )
    expect(wrapper.text()).not.toMatch(/not shown/i)
  })

  // changed by DM-328 (Р1): a parameter in the card of its stack, not "Server"
  it('puts the parameters in their own section, in sight', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const { wrapper } = await keys({ [PASSPORT]: OPEN })
    const params = wrapper.get('[data-test="keys-alpha"]')
    const row = params.get(
      '[data-test="field-params.alpha.A_VERY_LONG_PARAMETER_NAME_OF_THE_PRODUCT_0123"]',
    )
    expect(row.text()).toContain('p-1')
    expect(row.find('details').exists()).toBe(false)
    expect(wrapper.get('[data-test="keys-server"]').text()).not.toContain(
      'A_VERY_LONG_PARAMETER_NAME',
    )
  })
})

describe('the card of a server and the passport', () => {
  // changed by DM-344 (Р1): the passport is a tab of the server's page -- the
  // tabs lead to each other, the old address of the passport to its tab
  it('lead to each other', async () => {
    const card = await page(ServerView, { serverId: 's1' }, me(['passport']), {
      [SERVER]: head('test'),
      'GET /api/v1/servers/s1/runs': [],
      'GET /api/v1/servers/s1/verbs': [],
    })
    expect(card.wrapper.get('[data-test="tab-overview"]').attributes('href')).toBe('/servers/s1')
    expect(card.wrapper.get('[data-test="tab-passport"]').attributes('href')).toBe(
      '/servers/s1?tab=passport',
    )
  })

  it('shows the role and the name, never as a button to change (DM-221, В7)', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (keys)
    const withRole = {
      ...ready(),
      fields: [
        { path: ['server', 'name'], value: 'alpha-test' },
        { path: ['server', 'role'], value: 'test' },
        { path: ['product', 'ref'], value: 'main' },
        ...ready().fields,
      ],
    }
    // changed by DM-328 (Р1): the card "Server" of the server's page
    const { wrapper } = await keys({ [PASSPORT]: withRole })
    const role = wrapper.get('[data-test="field-server.role"]')
    expect(role.text()).toContain(BUILT_IN.en?.w.role.test)
    expect(role.find('[data-test="edit"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="field-server.name"] [data-test="edit"]').exists()).toBe(false)
    // the pair: the product's version is a field to change
    expect(wrapper.find('[data-test="field-product.ref"] [data-test="edit"]').exists()).toBe(true)
  })
})

// DM-235: a key typed in the Panel keeps its lines -- in every place a secret
// is typed; any other value keeps none, as the one-line field did.
describe('DM-235', () => {
  const KEY_TEXT =
    '-----BEGIN OPENSSH PRIVATE KEY-----\nbWFkZS11cC1rZXk=\n-----END OPENSSH PRIVATE KEY-----\n'
  const CHECK = 'POST /api/v1/servers/s1/passport/file/check'
  const REPLACE = 'PUT /api/v1/servers/s1/passport/file'
  const NEW_ONE = {
    problems: [],
    secrets: ['comms.ZOOM_SECRET'],
    known: [],
    name: 'alpha-test',
    role: 'test',
    domains: { frontend: 'test.alpha.example' },
  }
  const puts = (asked: { method: string; body: unknown }[]) =>
    asked.filter((call) => call.method === 'PUT').map((call) => call.body)

  async function typedInTheWindow(value: string, edited: boolean) {
    const { wrapper, asked } = await keys({ [PASSPORT]: ready(), [SECRET_PUT]: { version: NEXT } })
    if (edited) {
      await wrapper
        .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
        .trigger('click')
    } else {
      await wrapper.get('[data-test="new-secret"]').trigger('click')
      await wrapper.get('[data-test="stack"]').setValue('alpha')
      await wrapper.get('[data-test="key"]').setValue('GAMMA_KEY')
    }
    await wrapper.get('[data-test="secret-value"]').setValue(value)
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    return puts(asked)
  }

  async function typedInReplaced(value: string) {
    const { wrapper, asked } = await open({
      [PASSPORT]: ready(),
      [CHECK]: NEW_ONE,
      [REPLACE]: { version: 8 },
    })
    await wrapper.get('[data-test="replace-passport"]').trigger('click')
    const file = new File(['schema: 1\n'], 'passport.yaml')
    await wrapper
      .get('[data-test="replace-drop"]')
      .trigger('drop', { dataTransfer: { files: [file] } })
    await flushPromises()
    await wrapper.get('[data-test="ask-comms.ZOOM_SECRET"] textarea').setValue(value)
    await wrapper.get('[data-test="replace-save"]').trigger('click')
    await flushPromises()
    return puts(asked)
  }

  async function typedInMissing(value: string) {
    const { wrapper, asked } = await open({
      [PASSPORT]: { ...ready(), missing: ['comms.ZOOM_SECRET'] },
      [SECRET_PUT]: { version: 8 },
    })
    await wrapper.get('[data-test="missing-open"]').trigger('click')
    await wrapper.get('[data-test="ask-comms.ZOOM_SECRET"] textarea').setValue(value)
    await wrapper.get('[data-test="missing-save"]').trigger('click')
    await flushPromises()
    return puts(asked)
  }

  it('test_probe_DM_235_every_place_keeps_the_lines', async () => {
    expect(await typedInTheWindow(KEY_TEXT, true)).toEqual([
      { base: BASE, stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', value: KEY_TEXT },
    ])
    expect(await typedInTheWindow(KEY_TEXT, false)).toEqual([
      { base: BASE, stack: 'alpha', key: 'GAMMA_KEY', value: KEY_TEXT },
    ])
    expect(await typedInReplaced(KEY_TEXT)).toEqual([
      { passport: 'schema: 1\n', secrets: { 'comms.ZOOM_SECRET': KEY_TEXT } },
    ])
    expect(await typedInMissing(KEY_TEXT)).toEqual([
      { base: BASE, stack: 'comms', key: 'ZOOM_SECRET', value: KEY_TEXT },
    ])
  })

  it('test_probe_DM_235_other_secrets_as_today', async () => {
    // a value of one line pasted with its line break -- none, as the
    // one-line field took it out; a JSON object with a key inside -- one line
    const json = '{\n  "private_key": "-----BEGIN PRIVATE KEY-----\\nAA==\\n"\n}'
    const flat = '{  "private_key": "-----BEGIN PRIVATE KEY-----\\nAA==\\n"}'
    expect(await typedInTheWindow('typed-token-0123\r\n', true)).toEqual([
      { base: BASE, stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', value: 'typed-token-0123' },
    ])
    expect(await typedInTheWindow(json, false)).toEqual([
      { base: BASE, stack: 'alpha', key: 'GAMMA_KEY', value: flat },
    ])
    expect(await typedInReplaced('typed-zoom-0123\n')).toEqual([
      { passport: 'schema: 1\n', secrets: { 'comms.ZOOM_SECRET': 'typed-zoom-0123' } },
    ])
    // Enter in a value of one line sends the window, as it did
    const { wrapper, asked } = await keys({ [PASSPORT]: ready(), [SECRET_PUT]: { version: NEXT } })
    await wrapper
      .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
      .trigger('click')
    const field = wrapper.get('[data-test="secret-value"]')
    await field.setValue('typed-token-0456')
    await field.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(puts(asked)).toEqual([
      { base: BASE, stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', value: 'typed-token-0456' },
    ])
  })

  // Added by DM-235 (the dispatcher's word, 26.12): Enter inside a key is a
  // line of it -- the browser's own Enter is left to it, the form not sent;
  // the pair is a value of one line, whose Enter sends the window.
  it('test_probe_DM_235_enter_in_a_key_adds_a_line', async () => {
    const enter = (field: Element) => {
      const pressed = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true })
      field.dispatchEvent(pressed)
      return pressed.defaultPrevented
    }
    const { wrapper, asked } = await keys({ [PASSPORT]: ready(), [SECRET_PUT]: { version: NEXT } })
    await wrapper
      .get('[data-test="secret-comms.TELEGRAM_BOT_TOKEN"] [data-test="replace"]')
      .trigger('click')
    const field = wrapper.get('[data-test="secret-value"]')
    await field.setValue('-----BEGIN OPENSSH PRIVATE KEY-----')
    expect(enter(field.element)).toBe(false)
    await flushPromises()
    expect(puts(asked)).toEqual([])
    await field.setValue('typed-token-0789')
    expect(enter(field.element)).toBe(true)
    await flushPromises()
    expect(puts(asked)).toEqual([
      { base: BASE, stack: 'comms', key: 'TELEGRAM_BOT_TOKEN', value: 'typed-token-0789' },
    ])
    // the list of secrets: a key's Enter is a line there too
    const missing = await open({
      [PASSPORT]: { ...ready(), missing: ['comms.ZOOM_SECRET'] },
      [SECRET_PUT]: { version: 8 },
    })
    await missing.wrapper.get('[data-test="missing-open"]').trigger('click')
    const asking = missing.wrapper.get('[data-test="ask-comms.ZOOM_SECRET"] textarea')
    await asking.setValue('\n-----BEGIN PRIVATE KEY-----')
    expect(enter(asking.element)).toBe(false)
    await asking.setValue('typed-zoom-0789')
    expect(enter(asking.element)).toBe(true)
  })
})
