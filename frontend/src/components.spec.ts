import { describe, expect, it } from 'vitest'
import { button, EVERY, known, MACHINE, server } from './servers.fixtures'
import {
  behindHead,
  brandAct,
  machineAct,
  newerMachines,
  partWell,
  productAct,
  serviceUpdateAct,
  stacksOf,
  VERSION,
} from './components'
import type { Components } from './fleet'

// The components of a server and their updates (DM-238), each window's
// command written out literally.

const HEAD = '0123456789abcdef0123456789abcdef01234567'

function components(extra: Partial<Components> = {}): Components {
  return {
    machine: { version: '0.1.13' },
    product: {
      stack: 'shop',
      release: 'feedfacefeed',
      ref: 'dev',
      kind: 'branch',
      instance: 'beta',
      remote: {
        head: { commit: HEAD, committed_at: '2026-11-29T10:00:00Z' },
        tags: [
          { tag: 'v1.2.0', commit: HEAD, tagged_at: '2026-11-29T10:00:00Z' },
          { tag: 'v1.1.0', commit: 'aa', tagged_at: '2026-11-20T10:00:00Z' },
        ],
      },
    },
    brand: [
      {
        slot: 'skin',
        repo: 'git@x:o/brand.git',
        ref: 'main',
        kind: 'branch',
        release: '0123456789ab',
        remote: { head: { commit: HEAD, committed_at: '2026-11-29T10:00:00Z' }, tags: [] },
      },
    ],
    services: [{ stack: 'store', release: 'v4.2.0', locked: 'v4.2.0', tried: false }],
    ...extra,
  }
}

function at(role: string, extra: Partial<Components> = {}) {
  return known({ server: server({ role, components: components(extra) }) })
}

describe('the updates of the components', () => {
  it('the machine: to the newest release; the latest -- inactive, saying so', () => {
    const behind = known({
      server: server({ components: { ...components(), machine: { version: '0.1.12' } } }),
      buttons: [MACHINE],
    })
    const update = machineAct(behind)
    expect(update?.verb).toBe('self-update')
    expect(update?.dialog.args('v0.1.13')).toEqual({ tag: 'v0.1.13' })
    expect(update?.dialog.choice?.initial).toBe('v0.1.13')
    expect(update?.off).toBeNull()
    const latest = machineAct(
      known({ server: server({ components: components() }), buttons: [MACHINE] }),
    )
    expect(latest?.off?.key).toBe('comp.machine.latest_title')
    // the machine's own word is first: components.machine over the heartbeat's
    expect(newerMachines(at('test'))).toEqual([])
    expect(machineAct(known({ buttons: [button('doctor')] }))).toBeNull()
  })

  it('the machine: its releases from GitHub, newest first, and how fresh (DM-293)', () => {
    const fresh = known({
      server: server({ components: { ...components(), machine: { version: '0.1.12' } } }),
      buttons: [
        {
          ...MACHINE,
          schema: {
            type: 'object',
            properties: { tag: { type: 'string', enum: ['v0.1.12', 'v0.1.13', 'v0.1.25'] } },
          },
          releases: { at: '2026-12-14T03:00:00Z', said: null },
        },
      ],
    })
    const update = machineAct(fresh)
    expect(update?.dialog.choice?.options.map((o) => o.value)).toEqual(['v0.1.25', 'v0.1.13'])
    expect(update?.dialog.lines[1]?.key).toBe('comp.machine.releases_at')
    const stale = machineAct(
      known({
        server: fresh.server,
        buttons: [{ ...MACHINE, releases: { at: null, said: 'GitHub did not answer' } }],
      }),
    )
    expect(stale?.dialog.lines[1]).toEqual({
      key: 'comp.machine.releases_stale',
      params: { said: 'GitHub did not answer' },
    })
    expect(
      machineAct(known({ server: fresh.server, buttons: [MACHINE] }))?.dialog.lines[1]?.key,
    ).toBe('comp.machine.releases_unknown')
  })

  it('the brand: update brand, on every role', () => {
    for (const role of ['test', 'preview', 'prod']) {
      const brand = brandAct(at(role))
      expect(brand?.verb, role).toBe('update')
      expect(brand?.dialog.args(null), role).toEqual({ component: 'brand' })
    }
    expect(brandAct(at('test'))?.dialog.lines[0]).toEqual({
      key: 'comp.brand.what_branch',
      params: { branch: 'main' },
    })
    expect(brandAct(at('prod'))?.dialog.lines[0]?.key).toBe('comp.brand.what_passport')
    expect(brandAct(at('test', { brand: [] }))).toBeNull()
    // DM-241 (the live check of v0.1.5): a brand the passport pins by version
    // has no branch to update by -- inactive with its phrase on test; prod
    // goes by its passport
    const tagged = components().brand.map((b) => ({ ...b, kind: 'tag' as const, ref: 'v1.4.2' }))
    expect(brandAct(at('test', { brand: tagged }))?.off?.key).toBe('comp.brand.pinned')
    expect(brandAct(at('preview', { brand: tagged }))?.off?.key).toBe('comp.brand.pinned')
    expect(brandAct(at('prod', { brand: tagged }))?.off).toBeNull()
    expect(brandAct(at('test'))?.off).toBeNull()
  })

  it('the product: update <product> on test and preview, a release tag on prod', () => {
    // changed by DM-252 (the owner's word in DM-248): on test and preview the
    // version typed, the passport's ref at first, by deploy -- never inactive
    for (const role of ['test', 'preview']) {
      const update = productAct(at(role))
      expect(update?.verb, role).toBe('deploy')
      expect(update?.off, role).toBeNull()
      const ref = (components().product as { ref: string }).ref
      expect(update?.dialog.field?.initial, role).toBe(ref)
      expect(update?.dialog.field?.required, role).toBe(true)
      expect(update?.dialog.args(null, 'a1b2c3d'), role).toEqual({ ref: 'a1b2c3d' })
    }
    const deploy = productAct(at('prod'))
    expect(deploy?.verb).toBe('deploy')
    expect(deploy?.dialog.args('v1.1.0')).toEqual({ ref: 'v1.1.0' })
    expect(deploy?.dialog.choice?.options.map((o) => o.value)).toEqual(['v1.2.0', 'v1.1.0'])
    // the window names the product's own version, not a service's (live check 29.11)
    expect(productAct(at('test'))?.dialog.lines).toContainEqual({
      key: 'comp.product.now',
      params: { release: 'feedfac' },
    })
    const none = productAct(
      at('prod', {
        product: {
          ...(components().product as object),
          remote: { unmeasured: 'no-key' },
        } as Components['product'],
      }),
    )
    expect(none?.off?.key).toBe('comp.product.no_tags')
    expect(productAct(at('test', { product: { unmeasured: 'no-current' } }))).toBeNull()
  })

  it('a service: on test alone, the newest compatible or the version typed', () => {
    const services = components().services
    if (!Array.isArray(services) || !services[0]) throw new Error('no service')
    const store = services[0]
    const update = serviceUpdateAct(at('test'), store)
    expect(update?.dialog.args(null, '')).toEqual({ component: 'store' })
    expect(update?.dialog.args(null, '4.2.1')).toEqual({ component: 'store=4.2.1' })
    expect(update?.dialog.confirm(null, '4.2.1')).toEqual({
      key: 'comp.service.confirm_version',
      params: { version: '4.2.1' },
    })
    expect(update?.dialog.field?.pattern).toBe(VERSION)
    expect(new RegExp(VERSION).test('4.2.1')).toBe(true)
    for (const bad of ['v4.2.1', '4.2', '04.2.1', '4.2.1-rc']) {
      expect(new RegExp(VERSION).test(bad), bad).toBe(false)
    }
    expect(serviceUpdateAct(at('prod'), store)).toBeNull()
    expect(serviceUpdateAct(at('preview'), store)).toBeNull()
    expect(
      serviceUpdateAct(
        known({ server: server({ components: components() }), buttons: [button('doctor')] }),
        store,
      ),
    ).toBeNull()
  })

  it('needs the right for its verb', () => {
    const none = known({ server: server({ components: components() }), buttons: [] })
    expect(brandAct(none)).toBeNull()
    expect(productAct(none)).toBeNull()
    expect(EVERY.some((b) => b.verb === 'update')).toBe(true)
  })
})

describe('what the machine says of the components', () => {
  it('a branch has newer when its head is not the release', () => {
    const remote = { head: { commit: HEAD, committed_at: 'x' }, tags: [] }
    expect(behindHead('0123456789ab', remote)).toBe(false)
    expect(behindHead(HEAD, remote)).toBe(false)
    expect(behindHead('feedfacefeed', remote)).toBe(true)
    expect(behindHead('feedfacefeed', { tags: [] })).toBe(false)
    expect(behindHead('feedfacefeed', { unmeasured: 'no-key' })).toBe(false)
    expect(behindHead(null, remote)).toBe(false)
  })

  it('the product has its stack and every stack no component names', () => {
    const k = known({
      server: server({
        components: components(),
        stacks: ['shop', 'shop-files', 'store'].map((stack) => ({
          stack,
          release: null,
          services: [],
          entries: [],
        })),
      }),
    })
    expect(stacksOf(k, 'product').map((s) => s.stack)).toEqual(['shop', 'shop-files'])
    expect(stacksOf(k, 'store').map((s) => s.stack)).toEqual(['store'])
  })

  it('a part is well when the machine says it runs', () => {
    expect(
      ['active', 'running', 'failed', 'inactive', 'absent', 'unknown'].map((state) =>
        partWell({ part: 'agent', state }),
      ),
    ).toEqual([true, true, false, false, false, false])
  })
})
