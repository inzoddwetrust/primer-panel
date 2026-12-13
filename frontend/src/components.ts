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
// - the brand -- `update brand`: a test or preview server takes the newest
//   commit of the brand's branch; the product and the services stay;
// - the product -- on test and preview `update <product>` (test: the newest
//   code of its branch, services by its lock; preview: the passport's tag); on
//   prod the update is a chosen release tag (`deploy <tag>`) -- one place to
//   update on every role;
// - a service -- on test alone, `update <service>[=X.Y.Z]`: no version -- the
//   newest the product's range allows, the machine chooses; prod -- none, the
//   product's release gives its version.

import {
  REF,
  can,
  compareVersions,
  raw,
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

export const VERSION = '^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)$'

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
// release of a branch is its commit, maybe shortened).
export function behindHead(
  release: string | null,
  remote: Remote | { unmeasured: string },
): boolean {
  if (release === null || !measured(remote) || remote.head === undefined) return false
  return !remote.head.commit.startsWith(release) && !release.startsWith(remote.head.commit)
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

// The brand: `update brand`, every slot of it at once.
export function brandAct(known: Known): Act | null {
  const brand = componentsOf(known)?.brand ?? []
  if (brand.length === 0 || !can(known, 'update')) return null
  const branch = brand.find((b) => b.kind === 'branch')?.ref ?? null
  const prod = known.server.role === 'prod'
  // DM-241 (the live check of v0.1.5): a brand the passport pins by its
  // version has no branch to take the newest commit of -- the machine refuses
  // `update brand`; the button is inactive and says so
  const pinned = !prod && branch === null
  return {
    id: 'update-brand',
    verb: 'update',
    main: true,
    label: text('comp.update'),
    why: null,
    off: pinned ? text('comp.brand.pinned') : null,
    tag: null,
    dialog: dialog(
      text('comp.brand.title'),
      [
        branch !== null && !prod
          ? text('comp.brand.what_branch', { branch })
          : text('comp.brand.what_passport'),
        text('comp.brand.keeps'),
      ],
      () => text('comp.brand.confirm'),
      () => ({ component: 'brand' }),
    ),
  }
}

// The product: on test and preview `update <product>`; on prod a release tag
// to deploy, chosen from the tags the box's mirror holds.
export function productAct(known: Known): Act | null {
  const product = productOf(known)
  if (product === null) return null
  const name = product.stack
  const release = releaseOf(product.release)
  const shown = shortRelease(release) ?? ''
  if (known.server.role === 'prod') {
    if (!can(known, 'deploy')) return null
    const tags = measured(product.remote) ? product.remote.tags.map((t) => t.tag) : []
    const fresh = tags.find((tag) => tag !== release) ?? tags[0] ?? null
    return {
      id: `update-${name}`,
      verb: 'deploy',
      main: false,
      label: text('comp.update'),
      why: null,
      off: tags.length === 0 ? text('comp.product.no_tags') : null,
      tag: null,
      dialog: dialog(
        text('comp.product.deploy_title', { name }),
        [text('comp.product.now', { release: shown }), text('act.dialog.deploy.what')],
        (tag) => text('act.dialog.deploy.confirm', { tag: tag ?? '' }),
        (tag) => ({ ref: tag }),
        {
          choice: {
            label: text('act.dialog.deploy.version'),
            options: tags.map((tag) => ({
              value: tag,
              title: raw(tag),
              ...(tag === release ? { hint: [text('act.dialog.deploy.current')] } : {}),
            })),
            initial: fresh ?? '',
          },
        },
      ),
    }
  }
  // changed by DM-252 (the owner's word in DM-248): on test "Обновить" puts
  // the version typed -- a branch, a tag or a commit, the passport's ref at
  // first -- by `deploy <ref>`; never inactive
  if (!can(known, 'deploy')) return null
  const behind = behindHead(release, product.remote)
  const lines: Text[] = [text('comp.product.now', { release: shown })]
  if (behind) lines.push(text('comp.product.behind'))
  lines.push(text('comp.product.services'))
  return {
    id: `update-${name}`,
    verb: 'deploy',
    main: false,
    label: text('comp.update'),
    why: null,
    off: null,
    tag: null,
    dialog: dialog(
      text('comp.product.title', { name }),
      lines,
      (_, typed) => text('comp.product.put', { ref: typed ?? '' }),
      (_, typed) => ({ ref: typed }),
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

// A service: on test alone, the newest version of the product's range, or the
// one typed; prod -- no button.
export function serviceUpdateAct(known: Known, service: ServiceComponent): Act | null {
  if (known.server.role !== 'test' || !can(known, 'update')) return null
  const name = service.stack
  const release = releaseOf(service.release) ?? ''
  return {
    id: `update-${name}`,
    verb: 'update',
    main: false,
    label: text('comp.update'),
    why: null,
    off: null,
    tag: null,
    dialog: dialog(
      text('comp.service.title', { name }),
      [
        text('comp.service.now', { release }),
        text('comp.service.what'),
        text('comp.service.holds'),
      ],
      (_choice, typed) =>
        typed
          ? text('comp.service.confirm_version', { version: typed })
          : text('comp.service.confirm'),
      (_choice, typed) => ({ component: typed ? `${name}=${typed}` : name }),
      {
        field: {
          label: text('comp.service.field'),
          hint: text('comp.service.field_hint'),
          pattern: VERSION,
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
