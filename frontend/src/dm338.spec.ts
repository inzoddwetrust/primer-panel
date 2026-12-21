import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import ServerView from './views/ServerView.vue'
import { page } from './testing'
import type { Me } from './stores/me'
import type { Button } from './server'

// Probes of DM-338 (the Panel's side: a stack's warnings, protocol 1.19) and
// of DM-326 (the newest version of a service in its "↑" window). The form of
// the snapshot is the dispatcher's of 20.12: `warnings: list[str] | null` at
// each stack, `newest: str | null` at a service. Neutral names: the product
// `shop`, its service `pay`.

const P = '/api/v1/servers/s1'
const EXTRA = 'The key old-shop is not of this instance: remove it from PAY_KEYS.'
const OTHER = 'The setting of refunds is off: turn it on in the passport.'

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

const UPDATE: Button = {
  verb: 'update',
  preset: {},
  schema: { type: 'object', properties: {} },
  positionals: [],
  sure: false,
  name: 'never',
  destructive_options: {},
  sure_below: null,
}

type Said = { warnings?: string[] | null; warnings_read?: boolean }

function stack(name: string, said: Said) {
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
    ...said,
  }
}

function head(shop: Said, pay: Said, newest: string | null = null) {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'pa', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: '2026-12-20T10:00:00Z',
    machine_version: '0.1.30',
    machine_release: '0.1.30',
    verdict: null,
    stacks: [stack('shop', shop), stack('pay', pay)],
    health: null,
    ssl: null,
    measured_at: '2026-12-20T10:00:00Z',
    reasons: [],
    components: {
      machine: { version: '0.1.30' },
      product: {
        stack: 'shop',
        release: 'v1.0.0',
        ref: 'v1.0.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      brand: [],
      services: [
        {
          stack: 'pay',
          release: 'v0.9.0',
          locked: 'v0.9.0',
          tried: false,
          by_passport: false,
          newest,
        },
      ],
    },
  }
}

async function card(server: unknown) {
  return page(ServerView, { serverId: 's1' }, me(), {
    [`GET ${P}`]: server,
    [`GET ${P}/runs`]: [],
    [`GET ${P}/commands`]: [],
    [`GET ${P}/verbs`]: [UPDATE],
  })
}

afterEach(() => window.localStorage.clear())

describe('DM-338', () => {
  it('test_probe_DM_338_warning_on_the_card', async () => {
    // A stack's warnings on its own card, in its own words, in sight with the
    // card folded. The pairs: a stack that warns of nothing -- no block; a box
    // that says no warnings at all -- none.
    const { wrapper } = await card(
      head({ warnings: [EXTRA], warnings_read: true }, { warnings: [], warnings_read: true }),
    )
    // changed by DM-344 (п.2): in the strip at the top of the page, not
    // under the card's line -- the same words
    const shop = wrapper.get('[data-test="warnings-shop"]')
    expect(wrapper.find('[data-test="comp-shop"] [data-test="warnings-shop"]').exists()).toBe(false)
    expect(shop.findAll('[data-test="warning"]').map((p) => p.text())).toEqual([EXTRA])
    // changed by FIX DM-344: the card is a fold (`<details>`); shut, the strip
    // is in sight all the same
    const fold = wrapper.get('[data-test="comp-pay"]').element as HTMLDetailsElement
    expect(fold.hasAttribute('open')).toBe(false)
    expect(wrapper.find('[data-test="warnings-pay"]').exists()).toBe(false)
    const old = await card(head({}, {}))
    expect(old.wrapper.find('[data-test^="warnings-"]').exists()).toBe(false)
  })

  it('test_probe_DM_338_unknown_said', async () => {
    // A stack that did not answer: its warnings are said not known -- never
    // "none". The pair: it answered with none -- nothing said.
    const { wrapper } = await card(
      head({ warnings: null, warnings_read: true }, { warnings: [], warnings_read: true }),
    )
    expect(wrapper.get('[data-test="warnings-shop"] [data-test="warnings-unknown"]').text()).toBe(
      'The service did not answer: its warnings are not known.',
    )
    expect(wrapper.find('[data-test="warnings-window"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="warnings-pay"]').exists()).toBe(false)
  })

  it('test_probe_DM_338_new_warning_pops_once', async () => {
    // A warning this browser has not seen: a window once; "Seen" -- the next
    // visit has none, the line stays on the card. A new line -- a window with
    // it alone; a line gone and back -- new again; not known -- the set kept.
    const warned = (lines: string[] | null) =>
      head({ warnings: lines, warnings_read: true }, { warnings: [], warnings_read: true })
    const first = await card(warned([EXTRA]))
    const lines = (w: typeof first.wrapper) =>
      w.findAll('[data-test="new-warning"]').map((p) => p.text())
    expect(lines(first.wrapper)).toEqual([EXTRA])
    await first.wrapper.get('[data-test="warnings-seen"]').trigger('click')
    expect(first.wrapper.find('[data-test="warnings-window"]').exists()).toBe(false)
    first.wrapper.unmount()
    const again = await card(warned([EXTRA]))
    expect(again.wrapper.find('[data-test="warnings-window"]').exists()).toBe(false)
    expect(again.wrapper.get('[data-test="warnings-shop"]').text()).toContain(EXTRA)
    again.wrapper.unmount()
    const unknown = await card(warned(null))
    expect(unknown.wrapper.find('[data-test="warnings-window"]').exists()).toBe(false)
    unknown.wrapper.unmount()
    const more = await card(warned([EXTRA, OTHER]))
    expect(lines(more.wrapper)).toEqual([OTHER])
    await more.wrapper.get('[data-test="warnings-seen"]').trigger('click')
    more.wrapper.unmount()
    const gone = await card(warned([OTHER]))
    expect(gone.wrapper.find('[data-test="warnings-window"]').exists()).toBe(false)
    gone.wrapper.unmount()
    const back = await card(warned([EXTRA, OTHER]))
    expect(lines(back.wrapper)).toEqual([EXTRA])
  })
})

describe('DM-326', () => {
  it('test_probe_DM_326_newest_in_the_field', async () => {
    // The newest version in the product's range in the field of "↑", the
    // person may type another. The pairs: it is what runs, or not of the form
    // -- the field empty; unknown -- empty.
    // changed by DM-344 (п.4): the part's tile offers Update when a newer one
    // is out; its window has the newest chosen -- no field to type. The
    // pairs: what runs, not of the form, unknown -- no Update ("Up to date")
    const value = async (newest: string | null) => {
      const { wrapper } = await card(head({}, {}, newest))
      const button = wrapper.find('[data-test="button-update-pay"]')
      if (!button.exists()) return null
      await button.trigger('click')
      await flushPromises()
      const chosen = wrapper.get('[data-test="version-newest"] input')
      return (chosen.element as HTMLInputElement).checked
        ? (chosen.element as HTMLInputElement).value
        : null
    }
    expect(await value('0.9.2')).toBe('0.9.2')
    expect(await value('0.9.0')).toBeNull()
    expect(await value('v0.9.2')).toBeNull()
    expect(await value(null)).toBeNull()
  })
})
