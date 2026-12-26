import { describe, expect, it } from 'vitest'
import { button, EVERY, known, MACHINE, server } from './servers.fixtures'
import {
  behindHead,
  brandAct,
  machineAct,
  newerMachines,
  partWell,
  PASSPORT,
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

  it('test_probe_DM_310_the_brand_button_is_lit_only_when_there_is_something', () => {
    // DM-310 (the dispatcher's word 14.12): the brand's button opens "Apply on
    // the server" (PASSPORT, nothing typed); lit only when the box's mirror
    // has a newer commit of its branch or the passport asks another ref
    for (const role of ['test', 'preview', 'prod']) {
      const brand = brandAct(at(role))
      expect(brand?.verb, role).toBe(PASSPORT)
      expect(brand?.dialog.field, role).toBeNull()
      expect(brand?.dialog.choice, role).toBeNull()
      // the mirror's head is what stands: nothing to take
      expect(brand?.off, role).toEqual({ key: 'comp.brand.latest' })
    }
    const slot = components().brand[0]!
    const newer = [{ ...slot, release: 'fedcba987654' }]
    expect(brandAct(at('test', { brand: newer }))?.off).toBeNull()
    const asked = known({
      server: server({ components: components() }),
      changes: [{ component: 'brand skin', now: 'main', will: 'v1.4.2' }],
    })
    expect(brandAct(asked)?.off).toBeNull()
    // a product's change does not light the brand
    const product = known({
      server: server({ components: components() }),
      changes: [{ component: 'product', now: 'dev', will: 'v1.2.0' }],
    })
    expect(brandAct(product)?.off).toEqual({ key: 'comp.brand.latest' })
    // the mirror does not know the branch's head: "no data", not lit
    const blind = [{ ...slot, release: 'fedcba987654', remote: { unmeasured: 'no-key' } }]
    expect(brandAct(at('test', { brand: blind }))?.off).toEqual({ key: 'comp.brand.no_data' })
    // pinned by its version: lit only by the passport
    const tagged = components().brand.map((b) => ({ ...b, kind: 'tag' as const, ref: 'v1.4.2' }))
    expect(brandAct(at('test', { brand: tagged }))?.off).toEqual({ key: 'comp.brand.latest' })
    expect(brandAct(at('test', { brand: [] }))).toBeNull()
  })

  // DM-235, delivery 2 (R1 of the gate): the branch's newest commit as the
  // repository has it now (through the Panel's GitHub app) decides; the
  // box's mirror only where the Panel read no head of the slot
  it('test_probe_DM_235_the_brand_by_the_repository_s_head', () => {
    const slot = components().brand[0]!
    const fresh = 'f'.repeat(40)
    const withHeads = (brand: Components['brand'], heads: Record<string, string>) =>
      known({ server: server({ role: 'test', components: components({ brand }) }), heads })
    // the mirror says the newest stands; the repository has newer: lit
    expect(brandAct(withHeads([slot], { skin: fresh }))?.off).toBeNull()
    // the mirror says newer; the repository's newest is what stands: not lit
    const behind = [{ ...slot, release: 'fedcba987654' }]
    expect(brandAct(withHeads(behind, { skin: 'fedcba987654' + 'a'.repeat(28) }))?.off).toEqual({
      key: 'comp.brand.latest',
    })
    // the mirror blind, the repository read: known, not "no data"
    const blind = [{ ...slot, remote: { unmeasured: 'no-key' } }]
    expect(brandAct(withHeads(blind, { skin: fresh }))?.off).toBeNull()
  })

  it('the product: its version into the passport -- typed on test, a tag on prod (DM-310)', () => {
    // changed by DM-310 (the dispatcher's Р3): the version goes into the
    // passport's product.ref, then "Apply on the server"
    for (const role of ['test', 'preview']) {
      const update = productAct(at(role))
      expect(update?.verb, role).toBe(PASSPORT)
      expect(update?.off, role).toBeNull()
      const ref = (components().product as { ref: string }).ref
      expect(update?.dialog.field?.initial, role).toBe(ref)
      expect(update?.dialog.field?.required, role).toBe(true)
      expect(update?.dialog.args(null, 'a1b2c3d'), role).toEqual({
        path: ['product', 'ref'],
        value: 'a1b2c3d',
      })
    }
    const deploy = productAct(at('prod'))
    expect(deploy?.verb).toBe(PASSPORT)
    expect(deploy?.dialog.args('v1.1.0')).toEqual({ path: ['product', 'ref'], value: 'v1.1.0' })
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

  // changed by DM-326 (the machine v0.1.29, rule 20): the version typed goes
  // into the passport, `services.<stack>.version` -- typed always
  it('a service: on test alone, the version typed into the passport', () => {
    const services = components().services
    if (!Array.isArray(services) || !services[0]) throw new Error('no service')
    const store = services[0]
    const update = serviceUpdateAct(at('test'), store)
    expect(update?.verb).toBe(PASSPORT)
    // changed by DM-375 (Р3): the whole `services.<stack>` -- a service is
    // exactly one of version and commit, a commit it stood on goes
    expect(update?.dialog.args(null, '4.2.1')).toEqual({
      path: ['services', 'store'],
      value: { version: '4.2.1' },
    })
    expect(update?.dialog.field?.required).toBe(true)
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
