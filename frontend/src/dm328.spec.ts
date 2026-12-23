import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import ServerView from './views/ServerView.vue'
import { page } from './testing'
import { behindHead } from './components'
import type { Me } from './stores/me'
import type { Button } from './server'
import type { DeclaredFact, Shown } from './passport'
import { cardKey } from './remembered'

// Probes of DM-328 (the cards of the server's page, the secret as a
// dictionary) and of DM-326's window "Apply on the server" (the Panel's side).
// The names are neutral (the owner's rule): the product `shop`, its service
// `pay`, the brand slot `skin`.

const P = '/api/v1/servers/s1'
const COMMIT = 'ceaf412abcd1' + '0'.repeat(28)

function me(): Me {
  return {
    user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
    is_superadmin: false,
    projects: [
      {
        project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
        is_admin: false,
        permissions: ['passport', 'deploy_test'],
      },
    ],
    panel_grants: [],
  }
}

function stack(name: string) {
  return {
    stack: name,
    release: 'v1.0.0',
    services: [],
    entries: [
      {
        entry: name,
        persistent: false,
        services: [{ service: 'app', state: 'running', health: 'healthy' }],
      },
    ],
  }
}

function head(remoteHead = COMMIT) {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-20T10:00:00Z',
    machine_version: '0.1.28',
    machine_release: '0.1.28',
    verdict: null,
    stacks: [stack('shop'), stack('pay')],
    health: null,
    ssl: null,
    measured_at: '2026-12-20T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.28' },
      product: {
        stack: 'shop',
        release: 'v1.0.0',
        ref: 'v1.0.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      brand: [
        {
          slot: 'skin',
          repo: 'shop-skin',
          ref: 'main',
          kind: 'branch',
          release: 'shop-skin@ceaf412abcd1',
          remote: { head: { commit: remoteHead, committed_at: 'x' }, tags: [] },
        },
      ],
      services: [{ stack: 'pay', release: '0.9.0', locked: '0.8.0', tried: true }],
    },
  }
}

const DICT = '{"first":"one","second":{"n":2}}'

function passport(extra: Partial<Shown> = {}): Shown {
  return {
    state: 'ready',
    base: 7,
    version: 7,
    fields: [
      { path: ['product', 'ref'], value: 'v1.0.0' },
      { path: ['domains', 'frontend'], value: 'shop.example' },
      { path: ['domains', 'payhook'], value: 'pay.example' },
      { path: ['options'], value: ['checkout'] },
      { path: ['params', 'shop', 'TIMEZONE'], value: 'UTC' },
      { path: ['params', 'pay', 'CURRENCY'], value: 'EUR' },
      { path: ['packages', 'skin'], value: { repo: 'git@x:o/skin.git', branch: 'main' } },
    ],
    secrets: [
      { stack: 'pay', key: 'CONNECTIONS', state: 'set', value: DICT },
      { stack: 'shop', key: 'TOKEN', state: 'set', value: 'plain-token' },
    ],
    tls: [],
    rules: [],
    problems: [],
    apply: { version: 7, state: 'applied' },
    copy: { version: 7, behind: false, error: null, next_at: null },
    store: 'primer-ops',
    panel_key: 'k',
    ...extra,
  }
}

const FACT: DeclaredFact = {
  ref: 'v1.0.0',
  commit: COMMIT,
  domains: [
    { name: 'frontend', stack: 'shop', when: null },
    { name: 'payhook', stack: 'pay', when: 'checkout' },
  ],
  options: [
    { name: 'checkout', required: false },
    { name: 'login', required: false },
  ],
  asked: [
    { stack: 'pay', key: 'CONNECTIONS', when: 'checkout' },
    { stack: 'shop', key: 'TOKEN', when: 'login' },
  ],
  params: [
    { stack: 'shop', key: 'TIMEZONE', when: null },
    { stack: 'pay', key: 'CURRENCY', when: 'checkout' },
  ],
  verbs: [],
}

function changes(extra: Record<string, unknown> = {}) {
  return { version: 7, applied: 7, state: 'applied', changes: [], running: null, ...extra }
}

async function card(
  answers: Record<string, unknown> = {},
  server: unknown = head(),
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
      [`GET ${P}/verbs`]: [],
      [`GET ${P}/passport`]: passport(),
      [`GET ${P}/passport/changes`]: changes(),
      [`POST ${P}/declared`]: { ref: 'v1.0.0', state: 'read', fact: FACT, run_id: 'r1' },
      [`PUT ${P}/passport/field`]: { version: 8 },
      [`PUT ${P}/passport/secret`]: { version: 8 },
      ...answers,
    },
    at,
  )
}

// the server's page with its card "Server" opened: `declared` is read then.
// Changed by DM-344 (Р1, п.3, Р4): the keys are the passport's tab -- the
// page opened on it, `declared` read as the tab opens
async function opened(answers: Record<string, unknown> = {}) {
  const found = await card(answers, head(), '/servers/s1?tab=passport')
  await flushPromises()
  return found
}

function puts(asked: { method: string; path: string; body: unknown }[], path: string) {
  return asked.filter((a) => a.method === 'PUT' && a.path === path).map((a) => a.body)
}

afterEach(() => window.localStorage.clear())

describe('DM-328', () => {
  it('test_probe_DM_328_key_in_its_card', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (opened)
    // Each key in the card of its stack: a parameter and a secret of the
    // product's and of the service's, the product's version; a domain by the
    // stack `declared` gives it; the brand's package; the server's own. The
    // pair: none of a stack's keys in "Server".
    const { wrapper } = await opened()
    const keysOf = (card: string) =>
      wrapper
        .get(`[data-test="keys-${card}"]`)
        .findAll(':scope > [data-test^="field-"], :scope > [data-test^="secret-"]')
        .map((row) => row.attributes('data-test'))
    expect(keysOf('shop')).toEqual([
      'field-product.ref',
      'field-params.shop.TIMEZONE',
      'secret-shop.TOKEN',
    ])
    expect(keysOf('pay')).toEqual([
      'field-domains.payhook',
      'field-params.pay.CURRENCY',
      'secret-pay.CONNECTIONS',
    ])
    expect(keysOf('server')).toEqual(['field-domains.frontend'])
    expect(keysOf('brand')).toEqual(['field-packages.skin'])
    // each card is the component's own
    // changed by DM-344 (Р1, п.3): each in the block of its part on the tab
    expect(wrapper.find('[data-test="block-pay"] [data-test="keys-pay"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="block-brand"] [data-test="keys-brand"]').exists()).toBe(true)
  })

  it('test_probe_DM_328_one_option_two_cards', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (opened)
    // An option whose every key is of one stack, not the product's, is a
    // switch in that stack's card and in "Server" -- one field: a switch in
    // either sends `options` whole. The pair: an option of the product's keys
    // -- "Server" alone.
    const { wrapper, asked } = await opened()
    const pay = wrapper.get('[data-test="keys-pay"]')
    const server = wrapper.get('[data-test="keys-server"]')
    expect(pay.get('[data-test="option-checkout"]').text()).toContain('on')
    expect(server.get('[data-test="option-checkout"]').text()).toContain('on')
    expect(server.find('[data-test="option-login"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="keys-shop"]').find('[data-test^="option-"]').exists()).toBe(
      false,
    )
    expect(pay.find('[data-test="option-login"]').exists()).toBe(false)
    await pay.get('[data-test="switch-option-checkout"]').trigger('click')
    await flushPromises()
    await server.get('[data-test="switch-option-login"]').trigger('click')
    await flushPromises()
    expect(puts(asked, `${P}/passport/field`)).toEqual([
      { base: 7, path: ['options'], value: [] },
      { base: 7, path: ['options'], value: ['checkout', 'login'] },
    ])
  })

  it('test_probe_DM_328_card_stays_open', async () => {
    // A card opened stays open at the next visit (this browser, this
    // server); folded -- folded again. The pair: another card stays folded.
    // changed by FIX DM-344: a card is a fold of "Inside the box" -- a
    // `<details>`, open by its attribute, opened and shut by its own line
    const first = await card()
    const fold = (w: typeof first.wrapper, name: string) =>
      w.get(`[data-test="comp-${name}"]`).element as HTMLDetailsElement
    const turn = async (w: typeof first.wrapper, name: string, open: boolean) => {
      fold(w, name).open = open
      await w.get(`[data-test="comp-${name}"]`).trigger('toggle')
    }
    expect(fold(first.wrapper, 'pay').hasAttribute('open')).toBe(false)
    await turn(first.wrapper, 'pay', true)
    expect(window.localStorage.getItem(cardKey('s1', 'pay'))).toBe('open')
    first.wrapper.unmount()
    const again = await card()
    expect(fold(again.wrapper, 'pay').hasAttribute('open')).toBe(true)
    expect(fold(again.wrapper, 'server').hasAttribute('open')).toBe(false)
    await turn(again.wrapper, 'pay', false)
    again.wrapper.unmount()
    const third = await card()
    expect(fold(third.wrapper, 'pay').hasAttribute('open')).toBe(false)
  })

  it('test_probe_DM_328_dict_row_alone', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (opened)
    // A secret whose value is a JSON object: its rows; a row replaced,
    // removed or added alone -- each save carries every other key as it was,
    // in its order. The pair: a key that is there is no new one.
    const { wrapper, asked } = await opened()
    await wrapper.get('[data-test="secret-pay.CONNECTIONS"] [data-test="replace"]').trigger('click')
    const window_ = () => wrapper.get('[data-test="secret-window"]')
    expect(
      window_()
        .findAll('[data-test^="dict-row-"]')
        .map((r) => r.attributes('data-test')),
    ).toEqual(['dict-row-first', 'dict-row-second'])
    await window_().get('[data-test="dict-replace-first"]').trigger('click')
    await window_().get('[data-test="dict-text"]').setValue('uno')
    await window_().get('[data-test="dict-form"]').trigger('submit')
    await flushPromises()
    await window_().get('[data-test="dict-remove-second"]').trigger('click')
    await flushPromises()
    await window_().get('[data-test="dict-add"]').trigger('click')
    await window_().get('[data-test="dict-key"]').setValue('first')
    expect(window_().find('[data-test="dict-taken"]').exists()).toBe(true)
    expect((window_().get('[data-test="dict-save"]').element as HTMLButtonElement).disabled).toBe(
      true,
    )
    await window_().get('[data-test="dict-key"]').setValue('third')
    await window_().get('[data-test="dict-text"]').setValue('three')
    await window_().get('[data-test="dict-form"]').trigger('submit')
    await flushPromises()
    expect(puts(asked, `${P}/passport/secret`)).toEqual([
      { base: 7, stack: 'pay', key: 'CONNECTIONS', value: '{"first":"uno","second":{"n":2}}' },
      { base: 7, stack: 'pay', key: 'CONNECTIONS', value: '{"first":"one"}' },
      {
        base: 7,
        stack: 'pay',
        key: 'CONNECTIONS',
        value: '{"first":"one","second":{"n":2},"third":"three"}',
      },
    ])
  })

  it('test_probe_DM_328_not_an_object_warned', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (opened)
    // The whole text of a dictionary typed as no JSON object: warned large,
    // saved all the same. The pairs: a JSON object -- no warning; a plain
    // secret -- no rows, no warning.
    const { wrapper, asked } = await opened()
    await wrapper.get('[data-test="secret-pay.CONNECTIONS"] [data-test="replace"]').trigger('click')
    await wrapper.get('[data-test="dict-whole"]').trigger('click')
    const value = () => wrapper.get('[data-test="secret-value"]')
    expect((value().element as HTMLTextAreaElement).value).toContain('"first": "one"')
    expect(wrapper.find('[data-test="dict-not-object"]').exists()).toBe(false)
    await value().setValue('first=one')
    expect(wrapper.get('[data-test="dict-not-object"]').attributes('role')).toBe('alert')
    await wrapper.get('[data-test="secret-form"]').trigger('submit')
    await flushPromises()
    expect(puts(asked, `${P}/passport/secret`)).toEqual([
      { base: 7, stack: 'pay', key: 'CONNECTIONS', value: 'first=one' },
    ])
    await wrapper.get('[data-test="secret-shop.TOKEN"] [data-test="replace"]').trigger('click')
    expect(wrapper.find('[data-test="secret-dict"]').exists()).toBe(false)
    await value().setValue('first=one')
    expect(wrapper.find('[data-test="dict-not-object"]').exists()).toBe(false)
  })
})

describe('DM-328 fix', () => {
  it('test_probe_DM_328_param_dict_row_alone', async () => {
    // changed by DM-344 (Р1, п.3): the keys are the passport's tab (opened)
    // A parameter whose value is a JSON object: the same rows as a secret's --
    // a row replaced or removed alone, every other key as it was; the whole
    // text, no object -- warned large, saved all the same. The pair: a plain
    // parameter opens as its text.
    const ROUTES = '{"first":"one","second":"two"}'
    const { wrapper, asked } = await opened({
      [`GET ${P}/passport`]: passport({
        fields: [...passport().fields, { path: ['params', 'pay', 'ROUTES'], value: ROUTES }],
      }),
    })
    await wrapper.get('[data-test="field-params.pay.ROUTES"] [data-test="edit"]').trigger('click')
    const window_ = () => wrapper.get('[data-test="field-window"]')
    expect(
      window_()
        .findAll('[data-test^="dict-row-"]')
        .map((r) => r.attributes('data-test')),
    ).toEqual(['dict-row-first', 'dict-row-second'])
    await window_().get('[data-test="dict-replace-first"]').trigger('click')
    await window_().get('[data-test="dict-text"]').setValue('uno')
    await window_().get('[data-test="dict-form"]').trigger('submit')
    await flushPromises()
    await window_().get('[data-test="dict-remove-second"]').trigger('click')
    await flushPromises()
    await window_().get('[data-test="dict-whole"]').trigger('click')
    await window_().get('[data-test="field-text"]').setValue('first=one')
    expect(window_().get('[data-test="dict-not-object"]').attributes('role')).toBe('alert')
    await window_().get('[data-test="field-form"]').trigger('submit')
    await flushPromises()
    expect(puts(asked, `${P}/passport/field`)).toEqual([
      { base: 7, path: ['params', 'pay', 'ROUTES'], value: '{"first":"uno","second":"two"}' },
      { base: 7, path: ['params', 'pay', 'ROUTES'], value: '{"first":"one"}' },
      { base: 7, path: ['params', 'pay', 'ROUTES'], value: 'first=one' },
    ])
    await wrapper
      .get('[data-test="field-params.shop.TIMEZONE"] [data-test="edit"]')
      .trigger('click')
    expect(wrapper.find('[data-test="field-dict"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="field-form"]').exists()).toBe(true)
  })
})

describe('DM-326', () => {
  it('test_probe_DM_326_window_only_for_real_changes', async () => {
    // changed by FIX DM-344: the window never opens by itself -- saved and
    // not applied, with a real change or with none: the bar, no window; the
    // window by the bar's button alone. While the passport is being applied:
    // neither, the strip of the apply going. A package on a
    // branch whose release is `<repo>@<commit>` stands at the mirror's head.
    const nothing = await card({
      [`GET ${P}/passport/changes`]: changes({ applied: 6, state: 'pending' }),
    })
    expect(nothing.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    expect(nothing.wrapper.find('[data-test="apply-bar"]').exists()).toBe(true)
    const real = await card({
      [`GET ${P}/passport/changes`]: changes({
        applied: 6,
        state: 'pending',
        changes: [{ component: 'product', now: 'v1.0.0', will: 'v1.1.0' }],
      }),
    })
    expect(real.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    await real.wrapper.get('[data-test="apply-open"]').trigger('click')
    expect(real.wrapper.find('[data-test="apply-window"]').exists()).toBe(true)
    const going = await card({
      [`GET ${P}/passport/changes`]: changes({
        applied: 6,
        state: 'pending',
        changes: [{ component: 'product', now: 'v1.0.0', will: 'v1.1.0' }],
        running: { command_id: 'c1', run_id: null },
      }),
    })
    expect(going.wrapper.find('[data-test="apply-window"]').exists()).toBe(false)
    expect(going.wrapper.find('[data-test="apply-bar"]').exists()).toBe(false)
    expect(going.wrapper.find('[data-test="apply-running"]').exists()).toBe(true)
    expect(
      behindHead('shop-skin@ceaf412abcd1', {
        head: { commit: COMMIT, committed_at: 'x' },
        tags: [],
      }),
    ).toBe(false)
    expect(
      behindHead('shop-skin@ceaf412abcd1', {
        head: { commit: 'b'.repeat(40), committed_at: 'x' },
        tags: [],
      }),
    ).toBe(true)
  })

  it('test_probe_DM_326_lower_warned_in_the_window', async () => {
    // A service the apply puts below what runs: its line marked, the window
    // says it large. The pair: a line that is no lower -- no warning.
    // changed by FIX DM-344: the window is opened by the bar's button
    const lower = await card({
      [`GET ${P}/passport/changes`]: changes({
        applied: 6,
        state: 'pending',
        changes: [{ component: 'service pay', now: '0.9.0', will: '0.8.0', lower: true }],
      }),
    })
    await lower.wrapper.get('[data-test="apply-open"]').trigger('click')
    expect(lower.wrapper.get('[data-test="apply-lower"]').text()).toContain(
      'service pay 0.9.0 → 0.8.0',
    )
    expect(lower.wrapper.get('[data-test="change-service pay"]').classes()).toContain('warn')
    const up = await card({
      [`GET ${P}/passport/changes`]: changes({
        applied: 6,
        state: 'pending',
        changes: [{ component: 'service pay', now: '0.7.0', will: '0.8.0' }],
      }),
    })
    await up.wrapper.get('[data-test="apply-open"]').trigger('click')
    expect(up.wrapper.find('[data-test="apply-window"]').exists()).toBe(true)
    expect(up.wrapper.find('[data-test="apply-lower"]').exists()).toBe(false)
  })

  it('test_probe_DM_326_service_up_into_passport', async () => {
    // A service's "↑" on test: the version typed into the passport
    // (`services.<stack>.version`), then the window with that service's line
    // and how many other changes go with it; the field in the service's card;
    // a service the passport holds says so; the lock that reached the
    // passport's version -- the card says it is removed. The pair: no "↑" for
    // a person without `update`.
    // changed by DM-344 (п.4, Р3): the part's Update is its tile's -- its
    // window offers the newest and the one that runs, the newest chosen;
    // pressed, the version goes into the passport and the passport is applied,
    // one command, the window saying only this part changes; the field on the
    // passport's tab
    const update: Button = {
      verb: 'update',
      preset: {},
      schema: { type: 'object', properties: {} },
      positionals: [],
      sure: false,
      name: 'never',
      destructive_options: {},
      sure_below: null,
    }
    const held = head()
    held.components.services = [
      {
        stack: 'pay',
        release: 'v0.9.0',
        locked: 'v0.8.0',
        tried: true,
        by_passport: true,
        newest: '0.9.1',
      },
    ] as unknown as typeof held.components.services
    const { wrapper, asked } = await card(
      {
        [`GET ${P}/verbs`]: [update],
        [`GET ${P}/passport/changes`]: changes({ reached: {} }),
        [`POST ${P}/passport/apply`]: { id: 'c1', verb: 'update', state: 'queued', run_id: null },
      },
      held,
    )
    expect(wrapper.get('[data-test="comp-pay"]').text()).toContain('held by the passport')
    await wrapper.get('[data-test="button-update-pay"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="version-newest"]').text()).toContain('0.9.1')
    expect(wrapper.get('[data-test="version-current"]').text()).toContain('v0.9.0')
    expect(wrapper.get('[data-test="update-part-only"]').text()).toContain('Only pay changes')
    await wrapper.get('[data-test="update-go"]').trigger('click')
    await flushPromises()
    // changed by DM-375 (Р3): the whole `services.<stack>` -- a service is
    // exactly one of version and commit, a commit it stood on goes
    expect(puts(asked, `${P}/passport/field`)).toEqual([
      { base: 7, path: ['services', 'pay'], value: { version: '0.9.1' } },
    ])
    expect(
      asked.filter((a) => a.method === 'POST' && a.path === `${P}/passport/apply`),
    ).toHaveLength(1)
    const fresh = await card(
      {
        [`GET ${P}/passport`]: passport({
          fields: [...passport().fields, { path: ['services', 'pay', 'version'], value: '0.9.0' }],
        }),
        [`GET ${P}/passport/changes`]: changes({ reached: { shop: '2.0.0' } }),
      },
      held,
    )
    // changed by FIX DM-344: the lock reached is said at the foot of the fold
    expect(fresh.wrapper.get('[data-test="foot-shop"]').text()).toContain('2.0.0')
    expect(fresh.wrapper.find('[data-test="foot-pay"]').exists()).toBe(false)
    expect(fresh.wrapper.find('[data-test="button-update-pay"]').exists()).toBe(false)
    const tab = await card(
      {
        [`GET ${P}/passport`]: passport({
          fields: [...passport().fields, { path: ['services', 'pay', 'version'], value: '0.9.0' }],
        }),
      },
      held,
      '/servers/s1?tab=passport',
    )
    expect(
      tab.wrapper.find('[data-test="keys-pay"] [data-test="field-services.pay.version"]').exists(),
    ).toBe(true)
  })
})
