// The components of a server (DM-238; TZ of the machine 0.7.47 Q--S, TZ of the
// Panel 1.3): a component is what has its own repository -- the machine, the
// brand (the main one), the product, its services. Each is a line of "Что
// установлено" with its version, its state and its own update; there is no
// "update everything". What a component is, which version it runs and what its
// repository holds -- the machine says it (`components` of the full heartbeat);
// the Panel shows it and guesses nothing.
//
// Updates, by the server's role (the owner's word, 29.11):
// - the machine -- to its newest release (`self-update`);
// - changed by DM-310 (the owner's word 14.12, the dispatcher's Р3): the brand
//   and the product go through the passport and `update` -- one window "Apply
//   on the server" (the pseudo-verb PASSPORT: the card edits the passport, if
//   anything, and opens the window); no `update brand`, no `update <product>`
//   or `deploy` of their own any more. The product's version typed (test) or
//   chosen among the tags (prod) goes into `product.ref`; the brand has
//   nothing to type -- its button opens the window;
// - a service -- on test alone, `update <service>[=X.Y.Z]`: no version -- the
//   newest the product's range allows, the machine chooses; prod -- none, the
//   product's release gives its version.

import {
  REF,
  can,
  type Change,
  compareVersions,
  raw,
  commitOf,
  shortRelease,
  text,
  type Act,
  type Known,
  type Stack,
  type Text,
} from './actions'
import { measured, type Components, type MachinePart, type Remote } from './fleet'

export type Product = Exclude<Components['product'], { unmeasured: string }>
export type Brand = Components['brand'][number]
export type ServiceComponent = Exclude<Components['services'], { unmeasured: string }>[number]

// DM-310: the act whose window edits the passport (if anything) and then
// opens "Apply on the server"; its args: `{path, value}`, or none.
export const PASSPORT = 'passport'

export const VERSION = '^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)$'

// DM-375 (the machine's DM-354, contract 1 v1.19): a service of the passport
// is exactly one of `version` and `commit` (40 hex) -- "↑" writes the whole
// `services.<stack>`, so a commit it stood on goes with it; a service kept at
// what runs keeps a commit as a commit.
const COMMIT = /^[0-9a-f]{40}$/

// a type, not an interface: a dialog's args are `Record<string, unknown>`
export type FieldEdit = { path: string[]; value: unknown }

export function serviceAt(stack: string, release: string): FieldEdit {
  const ref = release.replace(/^v/, '')
  return { path: ['services', stack], value: COMMIT.test(ref) ? { commit: ref } : { version: ref } }
}

// What the passport's fields hold at `path`: the leaf there, or the mapping
// of the leaves under it (a whole `services.<stack>`); undefined -- nothing.
export function heldAt(fields: readonly FieldEdit[], path: readonly string[]): unknown {
  const key = path.join('.')
  const leaf = fields.find((field) => field.path.join('.') === key)
  if (leaf) return leaf.value
  const under = fields.filter(
    (field) => field.path.length > path.length && path.every((part, at) => field.path[at] === part),
  )
  if (under.length === 0) return undefined
  const found: Record<string, unknown> = {}
  for (const field of under) {
    let node = found
    const rest = field.path.slice(path.length)
    rest.slice(0, -1).forEach((part) => {
      node[part] = (node[part] as Record<string, unknown> | undefined) ?? {}
      node = node[part] as Record<string, unknown>
    })
    node[rest[rest.length - 1]!] = field.value
  }
  return found
}

// Two values of the passport the same: a leaf by its value, a mapping by its
// keys and their values whatever their order.
export function sameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false
  const left = a as Record<string, unknown>
  const right = b as Record<string, unknown>
  const keys = Object.keys(left)
  return (
    keys.length === Object.keys(right).length &&
    keys.every((key) => key in right && sameValue(left[key], right[key]))
  )
}

export function componentsOf(known: Known): Components | null {
  return known.server.components ?? null
}

export function productOf(known: Known): Product | null {
  const product = componentsOf(known)?.product
  return measured(product) ? product : null
}

export function servicesOf(known: Known): ServiceComponent[] {
  const services = componentsOf(known)?.services
  return measured(services) ? services : []
}

export function releaseOf(release: string | { unmeasured: string }): string | null {
  return measured(release) ? release : null
}

// The branch of a repository has a newer commit than the one that stands:
// the box's mirror knows its head, and the release is not that head (a
// release of a branch is its commit, maybe shortened, after `<repo>@` for a
// package).
export function behindHead(
  release: string | null,
  remote: Remote | { unmeasured: string },
): boolean {
  if (release === null || !measured(remote) || remote.head === undefined) return false
  // changed by DM-326: a package's release is `<repo>@<commit12>`
  const commit = commitOf(release)
  return !remote.head.commit.startsWith(commit) && !commit.startsWith(remote.head.commit)
}

// The machine's releases newer than the box's, the newest first: the tags of
// the button `self-update` (its field `tag`).
export function newerMachines(known: Known): string[] {
  const button = known.buttons.find((b) => b.verb === 'self-update')
  const field = button?.schema.properties['tag'] as { enum?: unknown } | undefined
  const tags = Array.isArray(field?.enum)
    ? field.enum.filter((t): t is string => typeof t === 'string')
    : []
  const version = componentsOf(known)?.machine.version ?? known.server.machine_version
  if (version === null) return []
  return tags
    .filter((tag) => compareVersions(tag, version) > 0)
    .sort((a, b) => compareVersions(b, a))
}

// DM-293: how fresh the list of the machine's releases is -- from GitHub,
// when; or why it is not fresh (the list kept is offered all the same)
function releasesLine(known: Known): Text {
  const told = known.buttons.find((b) => b.verb === 'self-update')?.releases ?? null
  if (told?.said) return text('comp.machine.releases_stale', { said: told.said })
  if (told?.at) {
    const at = new Date(told.at)
    const hhmm = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
    return text('comp.machine.releases_at', { at: hhmm })
  }
  return text('comp.machine.releases_unknown')
}

function dialog(
  title: Text,
  lines: Text[],
  confirm: (choice: string | null, typed?: string) => Text,
  args: (choice: string | null, typed?: string) => Record<string, unknown>,
  extra: Partial<Act['dialog']> = {},
): Act['dialog'] {
  return {
    title,
    lines,
    choice: null,
    many: false,
    field: null,
    chosen: null,
    warn: null,
    dangerous: false,
    confirm,
    args,
    ...extra,
  }
}

// The machine: its update, to the newest release; none newer -- the button
// stays, inactive, saying so.
export function machineAct(known: Known): Act | null {
  if (!can(known, 'self-update')) return null
  const newer = newerMachines(known)
  const newest = newer[0] ?? null
  const version = componentsOf(known)?.machine.version ?? known.server.machine_version
  return {
    id: 'update-machine',
    verb: 'self-update',
    main: false,
    label: text('comp.update'),
    why:
      newest !== null
        ? text('comp.machine.newer', { tag: newest })
        : version !== null
          ? text('comp.machine.latest_title')
          : null,
    off:
      version === null
        ? text('act.off.machine_unknown')
        : newest === null
          ? text('comp.machine.latest_title')
          : null,
    tag: null,
    dialog: dialog(
      text('act.dialog.self_update.title'),
      [text('comp.machine.what'), releasesLine(known)],
      (tag) => text('act.dialog.self_update.confirm', { tag: tag ?? '' }),
      (tag) => ({ tag }),
      {
        choice: {
          label: text('act.dialog.self_update.version'),
          options: newer.map((tag) => ({ value: tag, title: raw(tag) })),
          initial: newest ?? '',
        },
      },
    ),
  }
}

// The brand (changed by DM-310, the dispatcher's word 14.12): its button opens
// "Apply on the server". Lit only when there is something to take: the
// passport asks another ref of a slot, or a slot's branch has a newer commit
// in the box's mirror; else inactive -- "latest version", or "no data" when
// the mirror has no head of a branch (no key, not reachable).
export function brandAct(known: Known): Act | null {
  const brand = componentsOf(known)?.brand ?? []
  if (brand.length === 0 || !can(known, 'update')) return null
  const changes: Change[] = known.changes ?? []
  const asked = changes.some((c) => c.component.startsWith('brand '))
  // changed by DM-235 (R1 of the gate): the branch's newest commit as the
  // repository has it now, where the Panel read it; else the box's mirror
  const live = (slot: string) => known.heads?.[slot] ?? null
  const behind = (b: Brand) => {
    const head = live(b.slot)
    if (head === null) return behindHead(releaseOf(b.release), b.remote)
    const commit = commitOf(releaseOf(b.release) ?? '')
    return commit !== '' && !head.startsWith(commit) && !commit.startsWith(head)
  }
  const newer = brand.some((b) => b.kind === 'branch' && behind(b))
  const unknown = brand.some(
    (b) =>
      b.kind === 'branch' &&
      live(b.slot) === null &&
      (!measured(b.remote) || b.remote.head === undefined),
  )
  return {
    id: 'update-brand',
    verb: PASSPORT,
    main: true,
    label: text('comp.update'),
    why: null,
    off: asked || newer ? null : unknown ? text('comp.brand.no_data') : text('comp.brand.latest'),
    tag: null,
    dialog: dialog(
      text('comp.brand.title'),
      [],
      () => text('apply.go'),
      () => ({}),
    ),
  }
}

// The product (changed by DM-310): its version goes into the passport's
// `product.ref` -- typed on test and preview (the passport's ref at first),
// chosen among the tags of the box's mirror on prod -- then "Apply on the
// server" shows what changes.
export function productAct(known: Known): Act | null {
  const product = productOf(known)
  if (product === null || !can(known, 'update')) return null
  const name = product.stack
  const release = releaseOf(product.release)
  const shown = shortRelease(release) ?? ''
  const into = (ref: string) => ({ path: ['product', 'ref'], value: ref })
  if (known.server.role === 'prod') {
    // changed by DM-323 (Б8): the repository's tags now, when GitHub gave
    // them; else the box's mirror, said so
    const mirror = measured(product.remote) ? product.remote.tags.map((t) => t.tag) : []
    const live = known.tags?.live === true ? known.tags.tags : null
    const tags = live ?? mirror
    const fresh = tags.find((tag) => tag !== product.ref) ?? tags[0] ?? null
    return {
      id: `update-${name}`,
      verb: PASSPORT,
      main: false,
      label: text('comp.update'),
      why: null,
      off: tags.length === 0 ? text('comp.product.no_tags') : null,
      tag: null,
      dialog: dialog(
        text('comp.product.deploy_title', { name }),
        [
          text('comp.product.now', { release: shown }),
          text(live ? 'comp.product.tags_live' : 'comp.product.tags_mirror'),
          text('comp.passport_then'),
        ],
        (tag) => text('comp.into_passport', { ref: tag ?? '' }),
        (tag) => into(tag ?? ''),
        {
          choice: {
            label: text('act.dialog.deploy.version'),
            options: tags.map((tag) => ({
              value: tag,
              title: raw(tag),
              ...(tag === product.ref ? { hint: [text('act.dialog.deploy.current')] } : {}),
            })),
            initial: fresh ?? '',
          },
        },
      ),
    }
  }
  const behind = behindHead(release, product.remote)
  const lines: Text[] = [text('comp.product.now', { release: shown })]
  if (behind) lines.push(text('comp.product.behind'))
  lines.push(text('comp.passport_then'))
  return {
    id: `update-${name}`,
    verb: PASSPORT,
    main: false,
    label: text('comp.update'),
    why: null,
    off: null,
    tag: null,
    dialog: dialog(
      text('comp.product.title', { name }),
      lines,
      (_, typed) => text('comp.into_passport', { ref: typed ?? '' }),
      (_, typed) => into(typed ?? ''),
      {
        field: {
          label: text('comp.product.which'),
          hint: text('comp.product.which_hint'),
          pattern: REF,
          initial: product.ref,
          required: true,
        },
      },
    ),
  }
}

// DM-326 (the machine v0.1.30): the newest version of a service in the
// product's range, as the box says it -- offered in its field; one that is
// what runs, or not of the form X.Y.Z, is none (the dispatcher's Р5).
export function newestOf(service: ServiceComponent): string | null {
  const newest = service.newest ?? null
  if (newest === null || !new RegExp(VERSION).test(newest)) return null
  const release = releaseOf(service.release)
  return release !== null && release.replace(/^v/, '') === newest ? null : newest
}

// A service: on test alone (changed by DM-326, the machine v0.1.29, rule 20):
// its version goes into the passport, `services.<stack>.version` (DM-375: the
// whole `services.<stack>`, a commit it stood on goes, `serviceAt`) -- the
// deploy runs it in place of the lock's until the lock reaches it -- then
// "Apply on the server" with its line; prod -- no button. Changed by DM-326
// (v0.1.30): the field offers the newest version in the product's range.
export function serviceUpdateAct(known: Known, service: ServiceComponent): Act | null {
  if (known.server.role !== 'test' || !can(known, 'update')) return null
  const name = service.stack
  const release = releaseOf(service.release) ?? ''
  return {
    id: `update-${name}`,
    verb: PASSPORT,
    main: false,
    label: text('comp.update'),
    why: null,
    off: null,
    tag: null,
    dialog: dialog(
      text('comp.service.title', { name }),
      [
        text('comp.service.now', { release }),
        text('comp.service.holds'),
        text('comp.passport_then'),
      ],
      (_choice, typed) => text('comp.into_passport', { ref: typed ?? '' }),
      (_choice, typed) => serviceAt(name, typed ?? ''),
      {
        field: {
          label: text('comp.service.field'),
          hint: text('comp.service.field_hint'),
          pattern: VERSION,
          required: true,
          ...(newestOf(service) === null ? {} : { initial: newestOf(service) ?? '' }),
        },
      },
    ),
  }
}

// The stacks a component's containers are of: a service -- its own stack; the
// product -- its stack and every stack no component names (a part of the
// product from its own repository, as a storage of its files).
export function stacksOf(known: Known, component: 'product' | string): Stack[] {
  const stacks = known.server.stacks ?? []
  const product = productOf(known)?.stack ?? null
  const services = new Set(servicesOf(known).map((s) => s.stack))
  if (component === 'product') {
    return stacks.filter(
      (s) => s.stack === product || (s.stack !== product && !services.has(s.stack)),
    )
  }
  return stacks.filter((s) => s.stack === component)
}

// The parts of the machine, as it says them; unmeasured -- none shown.
export function partsOf(known: Known): MachinePart[] | null {
  const parts = known.server.machine_parts
  return measured(parts) ? parts : null
}

// A part is well: the agent and a timer active, a container of the edge or
// the proxy running.
export function partWell(part: MachinePart): boolean {
  return part.state === 'active' || part.state === 'running'
}
