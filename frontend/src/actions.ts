// The actions of a server's page (DM-229): what a person can do on it, as
// tasks, not as the machine's verbs -- by the server's role, by what stands on
// it, and by the person's rights. Pure: the page passes what it knows, this
// says which buttons there are, under which group, with which phrase, and what
// their window asks and queues.
//
// Rules (the owner's, 29.11):
// - the main button by the role: a test server (and a preview) is updated to
//   the latest code of its branch (`update`); a production one gets a chosen
//   version (`deploy <tag>`); a server with nothing on it -- "Install". A test
//   server has no "roll back": the machine puts the code of its branch;
// - "Update the machine" -- only to a version newer than the box's; none newer
//   -- the button stays, inactive, with a phrase;
// - "Renew the certificate" -- only when the certificate is due or a renewal
//   by the timer failed;
// - the database: "Copy a database" (whose -- chosen) and "Restore from a copy"
//   (the copy -- chosen from the list the verdicts name);
// - start, stop, restart -- at each stack's entry and each container, by its
//   state, no form;
// - every action goes through a window; a dangerous one asks a tick, and the
//   Panel puts the server's name in `confirm` (R-18 cancelled by the owner).
// A person without the right for a verb has no button for it: the API's
// buttons (`/verbs`) are the person's rights.
//
// Every phrase is a key of the texts with its parameters; a name the Panel
// does not translate (a product, a tag, a stack) is a parameter.

import type { FleetServer } from './fleet'
import { LINES, LOG_LINES, remember, remembered } from './remembered'
import type { ProductVerb } from './passport'
import type { Button } from './server'

export interface Text {
  key: string
  params?: Record<string, string | number>
}

export type Group = 'product' | 'commands' | 'server' | 'data' | 'danger'

export interface Option {
  value: string
  title: Text
  // Shown beside the title, joined by " · ".
  hint?: Text[]
}

// A ref of git a test box takes (DM-248): a branch, a tag, a commit by its
// hex -- the machine checks it; the page asks no space, no control sign.
export const REF = '^[^\\s~^:?*\\[\\\\]+$'

export interface Dialog {
  title: Text
  lines: Text[]
  choice: { label: Text; options: Option[]; initial: string } | null
  // DM-238: the choice is of several (check boxes, all checked at first) --
  // one command for each chosen
  many: boolean
  // DM-238: an optional field to type, with its pattern (a service's version):
  // empty -- the machine chooses
  // DM-252: ``initial`` -- typed in at first (the passport's ref);
  // ``required`` -- the action needs a value
  field: {
    label: Text
    hint: Text
    pattern: string
    initial?: string
    required?: boolean
  } | null
  // Lines that follow the choice (what a restore loses, by its copy).
  chosen: ((choice: string | null) => Text[]) | null
  // DM-323: fields typed by name (a product command's `args`), each required
  fields?: { name: string; label: Text }[]
  // DM-323: the server's name typed before the confirmation (a destructive
  // product command)
  typeName?: string
  // A red line of what the person risks, without a tick (a stop on prod).
  warn: Text | null
  // Dangerous: what is lost is said, and the confirmation waits for a tick.
  dangerous: boolean
  confirm: (choice: string | null, typed?: string) => Text
  args: (
    choice: string | null,
    typed?: string,
    values?: Record<string, string>,
  ) => Record<string, unknown>
}

export interface Act {
  id: string
  verb: string
  main: boolean
  label: Text
  why: Text | null
  // Inactive, and why; null -- active.
  off: Text | null
  tag: Text | null
  dialog: Dialog
}

export interface Copy {
  entry: string
  path: string
  bytes: number
  kind: 'manual' | 'backup' | 'before_restore'
  at: string
  run_id: string
}

export interface Release {
  release: string
  at: string
  run_id: string
}

export interface Releases {
  root: string | null
  current: Release | null
  previous: Release | null
  deployed: string[]
}

export interface Profile {
  entry: string
  profile: string
}

export type Stack = NonNullable<FleetServer['stacks']>[number]
export type Entry = NonNullable<Stack['entries']>[number]
export type Service = NonNullable<Entry['services']>[number]

export interface Known {
  server: FleetServer
  buttons: Button[]
  releases: Releases | null
  copies: Copy[] | null
  // The branch of a test server (the passport's `product.ref`), or null.
  branch: string | null
  // The ref the last `doctor` found new code on (`fetch_root:fetch`), or null.
  behind: string | null
  // The profiles of the last `seed --list`; null -- none read yet.
  profiles: Profile[] | null
  // When the last renewal by the timer failed, or null.
  renewFailed: string | null
  // DM-310: what applying the passport changes (GET .../passport/changes);
  // null or absent -- not read
  changes?: Change[] | null
  // DM-323: the commands the installed version of the product declares (the
  // machine's `declared`); null or absent -- not read
  verbs?: ProductVerb[] | null
  // DM-323 (Б8): the tags of the product's repository now (GitHub);
  // null or absent -- not read, `live: false` -- GitHub did not answer
  tags?: { tags: string[]; live: boolean } | null
  // DM-235 (R1 of the gate): the newest commit of each brand slot's branch as
  // the repository has it now (through the Panel's GitHub app), by slot;
  // a slot not in it -- the box's mirror says
  heads?: Record<string, string> | null
  // A moment as the page shows it ("17 February"), and a size of bytes.
  when: (moment: string) => string
  size: (bytes: number) => string
  now: Date
}

// DM-310: a line of the window "Apply on the server": a component, as the
// box runs it now (null -- not measured) and as the passport makes it.
export interface Change {
  component: string
  now: string | null
  // changed by DM-326: null -- a service back to the lock of a new ref
  will: string | null
  // DM-326: the apply puts it below the version that stands
  lower?: boolean
}

export interface Board {
  groups: { group: Group; acts: Act[]; notes: Text[] }[]
}

const DAY_MS = 86_400_000
// The certificate is due this close to its end even when the box measured no
// moment of renewal (the machine's own window is the box's renews_from).
const DUE_DAYS = 7

export const raw = (v: string): Text => ({ key: 'common.raw', params: { v } })
export const text = (key: string, params?: Record<string, string | number>): Text =>
  params === undefined ? { key } : { key, params }

// Whether a run of `verb` with `args` destroys -- the machine's mark of the
// verb (`Verb.destroys`, DM-198), which the API gives with its button
// (`name`: always, or when an argument has one of `destructive_options`).
// Changed by DM-241: the Panel keeps no list of destructive verbs of its own.
export function destroys(known: Known, verb: string, args: Record<string, unknown>): boolean {
  const button = known.buttons.find((b) => b.verb === verb)
  if (!button) return false
  if (button.name === 'always') return true
  if (button.name !== 'when') return false
  return Object.entries(button.destructive_options).some(([field, values]) =>
    values.includes(args[field]),
  )
}

export function can(known: Known, verb: string): boolean {
  return known.buttons.some((b) => b.verb === verb)
}

// A release as the page shows it: a commit by its 7 first signs, a tag as it is.
// DM-326: the commit of a release on a branch -- a package's release is
// `<repo>@<commit12>`, the product's the commit itself.
export function commitOf(release: string): string {
  const at = release.lastIndexOf('@')
  return at < 0 ? release : release.slice(at + 1)
}

export function shortRelease(release: string | null): string | null {
  if (release === null) return null
  // a commit, whole or shortened (a brand's release is its commit's 12 signs,
  // DM-238), by its 7 first signs; a tag as it is
  return /^[0-9a-f]{7,40}$/.test(release) ? release.slice(0, 7) : release
}

// "v0.1.13" and "0.1.13" compared by their numbers; a part that is no number
// counts as 0.
export function compareVersions(a: string, b: string): number {
  const parts = (v: string) =>
    v
      .replace(/^v/, '')
      .split('.')
      .map((p) => Number.parseInt(p, 10) || 0)
  const x = parts(a)
  const y = parts(b)
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] ?? 0) - (y[i] ?? 0)
    if (d !== 0) return d
  }
  return 0
}

// Whether the certificate is to be renewed by hand: the timer's renewal
// failed, or its time came (the box's renews_from, or DUE_DAYS before its end).
export function certificateDue(known: Known): boolean {
  const ssl = known.server.ssl
  if (ssl === null) return false
  if (known.renewFailed !== null) return true
  if (ssl.renews_from === null) return false // renewed by the passport
  const now = known.now.getTime()
  return now >= Date.parse(ssl.renews_from) || Date.parse(ssl.expires) - now < DUE_DAYS * DAY_MS
}

export function entriesOf(server: FleetServer): Entry[] | null {
  if (server.stacks === null) return null
  const found: Entry[] = []
  for (const stack of server.stacks) {
    if (stack.entries === null || stack.entries === undefined) return null
    found.push(...stack.entries)
  }
  return found
}

// The entries whose database can be copied (DM-238): those the machine says
// have one (`database: true`); a machine that says it of none -- every entry,
// as before it said it.
export function basesOf(server: FleetServer): string[] {
  const entries = entriesOf(server) ?? []
  if (entries.every((e) => e.database === undefined || e.database === null)) {
    return entries.map((e) => e.entry)
  }
  return entries.filter((e) => e.database === true).map((e) => e.entry)
}

// What a reinstall or a removal keeps: the volumes of a persistent entry.
function lostAndKept(server: FleetServer): Text[] {
  const entries = entriesOf(server)
  if (entries === null || entries.length === 0) return []
  const lost = entries.filter((e) => !e.persistent).map((e) => e.entry)
  const kept = entries.filter((e) => e.persistent).map((e) => e.entry)
  const lines: Text[] = []
  if (lost.length) lines.push(text('act.why.lost', { list: lost.join(', ') }))
  if (kept.length) lines.push(text('act.why.kept', { list: kept.join(', ') }))
  return lines
}

export function simple(
  id: string,
  verb: string,
  label: Text,
  why: Text | null,
  dialog: Pick<Dialog, 'title' | 'lines' | 'confirm'> & Partial<Dialog>,
  extra: Partial<Act> = {},
): Act {
  return {
    id,
    verb,
    main: false,
    label,
    why,
    off: null,
    tag: null,
    dialog: {
      choice: null,
      many: false,
      field: null,
      chosen: null,
      warn: null,
      dangerous: false,
      args: () => ({}),
      ...dialog,
    },
    ...extra,
  }
}

function productActs(known: Known, installed: boolean | null): { acts: Act[]; notes: Text[] } {
  const server = known.server
  const product = server.project.name
  const acts: Act[] = []
  const notes: Text[] = []
  const unknown = installed === null ? text('act.off.no_data') : null
  const test = server.role !== 'prod'
  if (installed === false) {
    if (can(known, 'install')) {
      acts.push(
        simple(
          'install',
          'install',
          text('act.label.install', { product }),
          text('act.why.install', { product }),
          {
            title: text('act.dialog.install.title', { product }),
            lines: [text('act.dialog.install.what', { product })],
            confirm: () => text('act.dialog.install.confirm', { product }),
          },
          { main: true },
        ),
      )
    }
    return { acts, notes }
  }
  // DM-252 (the machine's DM-248): a test box rolls back to any ref -- a
  // branch, a tag or a commit, typed; none -- the previous release
  if (known.server.role === 'test' && can(known, 'rollback')) {
    acts.push({
      id: 'rollback',
      verb: 'rollback',
      main: false,
      label: text('act.label.rollback_bare'),
      why: null,
      off: unknown,
      tag: null,
      dialog: {
        title: text('act.dialog.rollback.title_test', { product }),
        lines: [text('act.dialog.rollback.test_any')],
        choice: null,
        many: false,
        field: {
          label: text('act.dialog.rollback.ref'),
          hint: text('act.dialog.rollback.ref_hint'),
          pattern: REF,
        },
        chosen: null,
        warn: null,
        dangerous: false,
        confirm: (_: string | null, typed?: string) =>
          typed
            ? text('act.dialog.rollback.confirm_ref', { ref: typed })
            : text('act.label.rollback_bare'),
        args: (_: string | null, typed?: string) => (typed ? { ref: typed } : {}),
      },
    })
  }
  if (!test && can(known, 'rollback')) {
    const previous = known.releases?.previous ?? null
    const current = known.releases?.current ?? null
    const release = previous?.release ?? ''
    const lines: Text[] = []
    if (current !== null) lines.push(text('act.dialog.rollback.now', { release: current.release }))
    lines.push(text('act.dialog.rollback.refuse'))
    acts.push(
      simple(
        'rollback',
        'rollback',
        previous === null
          ? text('act.label.rollback_bare')
          : text('act.label.rollback', { release }),
        current === null ? null : text('act.why.rollback', { date: known.when(current.at) }),
        {
          title: text('act.dialog.rollback.title', { product, release }),
          lines,
          confirm: () => text('act.dialog.rollback.confirm', { release }),
        },
        { off: unknown ?? (previous === null ? text('act.off.no_previous') : null) },
      ),
    )
  }
  if (test && can(known, 'seed')) acts.push(seedAct(known, unknown))
  // DM-238: an update is at each component, in "Что установлено"
  return { acts, notes }
}

function seedAct(known: Known, unknown: Text | null): Act {
  const product = known.server.project.name
  const profiles = known.profiles ?? []
  const value = (p: Profile) => `${p.entry}\u0000${p.profile}`
  if (profiles.length === 0) {
    return simple(
      'seed',
      'seed',
      text('act.label.seed'),
      text('act.why.seed', { product }),
      {
        title: text('act.dialog.seed.title', { product }),
        lines: [text('act.dialog.seed.unknown', { product })],
        confirm: () => text('act.dialog.seed.list'),
        args: () => ({ list_: true }),
      },
      { off: unknown, tag: text('act.tag_test') },
    )
  }
  return simple(
    'seed',
    'seed',
    text('act.label.seed'),
    text('act.why.seed', { product }),
    {
      title: text('act.dialog.seed.title', { product }),
      lines: [text('act.dialog.seed.what', { product })],
      choice: {
        label: text('act.dialog.seed.profile'),
        options: profiles.map((p) => ({
          value: value(p),
          title: text('act.dialog.seed.option', { profile: p.profile, entry: p.entry }),
        })),
        initial: value(profiles[0] as Profile),
      },
      confirm: () => text('act.dialog.seed.confirm'),
      args: (chosen) => {
        const [stack, profile] = (chosen ?? '').split('\u0000')
        return { stack, profile }
      },
    },
    { off: unknown, tag: text('act.tag_test') },
  )
}

function serverActs(known: Known): { acts: Act[]; notes: Text[] } {
  const server = known.server
  const acts: Act[] = []
  const notes: Text[] = []
  if (can(known, 'doctor')) {
    acts.push(
      simple('doctor', 'doctor', text('act.label.doctor'), text('act.why.doctor'), {
        title: text('act.dialog.doctor.title'),
        lines: [text('act.dialog.doctor.what')],
        confirm: () => text('act.dialog.doctor.confirm'),
      }),
    )
  }
  if (can(known, 'gc')) {
    acts.push(
      simple('gc', 'gc', text('act.label.gc'), text('act.why.gc'), {
        title: text('act.dialog.gc.title'),
        lines: [text('act.dialog.gc.what')],
        confirm: () => text('act.dialog.gc.confirm'),
      }),
    )
  }
  const ssl = server.ssl
  if (ssl !== null && can(known, 'ssl') && certificateDue(known)) {
    acts.push(
      simple(
        'ssl',
        'ssl',
        text('act.label.ssl'),
        known.renewFailed !== null
          ? text('act.why.ssl_failed', { date: known.when(known.renewFailed) })
          : text('act.why.ssl_due', { date: known.when(ssl.expires) }),
        {
          title: text('act.dialog.ssl.title'),
          lines: [text('act.dialog.ssl.what')],
          confirm: () => text('act.dialog.ssl.confirm'),
          args: () => ({ action: 'renew' }),
        },
      ),
    )
  } else if (ssl !== null) {
    notes.push(text(ssl.renews_from === null ? 'act.note.ssl_passport' : 'act.note.ssl_auto'))
  }
  return { acts, notes }
}

function dataActs(known: Known, installed: boolean | null): Act[] {
  if (installed === false) return []
  const acts: Act[] = []
  const unknown = installed === null ? text('act.off.no_data') : null
  const server = known.server
  if (can(known, 'backup')) {
    acts.push(
      simple(
        'backup',
        'backup',
        text('act.label.backup'),
        text('act.why.backup'),
        {
          title: text('act.dialog.backup.title'),
          lines: [text('act.dialog.backup.what'), text('act.dialog.backup.off')],
          confirm: () => text('act.dialog.backup.confirm'),
        },
        { off: unknown },
      ),
    )
  }
  if (!can(known, 'db')) return acts
  const entries = basesOf(server)
  acts.push({
    id: 'db-dump',
    verb: 'db',
    main: false,
    label: text('act.label.dump'),
    why: entries.length ? text('act.why.dump', { entries: entries.join(', ') }) : null,
    off: unknown ?? (entries.length === 0 ? text('act.off.no_bases') : null),
    tag: null,
    dialog: {
      title: text('act.dialog.dump.title'),
      lines: [text('act.dialog.dump.what')],
      choice: {
        label: text('act.dialog.dump.whose'),
        options: entries.map((entry) => ({ value: entry, title: raw(entry) })),
        initial: entries[0] ?? '',
      },
      // DM-238: every base checked at first, a command for each
      many: true,
      field: null,
      chosen: null,
      warn: null,
      dangerous: false,
      confirm: () => text('act.dialog.dump.confirm'),
      args: (entry) => ({ action: 'dump', stack: entry }),
    },
  })
  const copies = known.copies ?? []
  const byPath = new Map(copies.map((c) => [c.path, c]))
  const first = copies[0] ?? null
  acts.push({
    id: 'db-restore',
    verb: 'db',
    main: false,
    label: text('act.label.restore'),
    why: text('act.why.restore'),
    off: unknown ?? (copies.length === 0 ? text('act.off.no_copies') : null),
    tag: null,
    dialog: {
      title: text('act.dialog.restore.title'),
      lines: [text('act.dialog.restore.insurance')],
      choice: {
        label: text('act.dialog.restore.copy'),
        options: copies.map((c) => ({
          value: c.path,
          title: raw(known.when(c.at)),
          hint: [text(`act.dialog.kind.${c.kind}`), raw(c.entry), raw(known.size(c.bytes))],
        })),
        initial: first?.path ?? '',
      },
      many: false,
      field: null,
      chosen: (path) => {
        const copy = byPath.get(path ?? '')
        return copy
          ? [text('act.dialog.restore.lost', { entry: copy.entry, date: known.when(copy.at) })]
          : []
      },
      warn: null,
      dangerous: destroys(known, 'db', { action: 'restore' }),
      confirm: (path) => {
        const copy = byPath.get(path ?? '')
        return text('act.dialog.restore.confirm', { date: copy ? known.when(copy.at) : '' })
      },
      args: (path) => {
        const copy = byPath.get(path ?? '')
        return {
          action: 'restore',
          stack: copy?.entry ?? '',
          dump: path,
          confirm: server.name,
        }
      },
    },
  })
  return acts
}

function dangerActs(known: Known, installed: boolean | null): Act[] {
  if (installed === false) return []
  const server = known.server
  const product = server.project.name
  const unknown = installed === null ? text('act.off.no_data') : null
  const loss = lostAndKept(server)
  const acts: Act[] = []
  if (can(known, 'reinstall')) {
    acts.push(
      simple(
        'reinstall',
        'reinstall',
        text('act.label.reinstall'),
        text('act.why.reinstall', { product }),
        {
          title: text('act.dialog.reinstall.title', { product }),
          lines: [text('act.dialog.reinstall.what', { product }), ...loss],
          dangerous: destroys(known, 'reinstall', {}),
          confirm: () => text('act.dialog.reinstall.confirm'),
          args: () => ({ confirm: server.name }),
        },
        { off: unknown },
      ),
    )
  }
  if (can(known, 'destroy')) {
    acts.push(
      simple(
        'destroy',
        'destroy',
        text('act.label.destroy'),
        text('act.why.destroy', { product }),
        {
          title: text('act.dialog.destroy.title', { product }),
          lines: [text('act.dialog.destroy.what', { product }), ...loss],
          dangerous: destroys(known, 'destroy', {}),
          confirm: () => text('act.dialog.destroy.confirm', { product }),
          args: () => ({ confirm: server.name }),
        },
        { off: unknown },
      ),
    )
  }
  return acts
}

// DM-323: the product's own commands (`primer.yaml` `verbs`, read by the
// machine's `declared`): a button each, under its name, on the roles it runs
// on; its window asks its `args`, each by name; a destructive one asks the
// server's name typed; on prod the window warns. Queued as the machine's
// `verb {name, pairs: ["arg=value"], confirm}`. No product's name here.
export function commandActs(known: Known): Act[] {
  if (!can(known, 'verb')) return []
  const server = known.server
  const prod = server.role === 'prod'
  return (known.verbs ?? [])
    .filter((verb) => verb.roles === null || verb.roles.includes(server.role))
    .map((verb) => ({
      id: `verb-${verb.stack}-${verb.name}`,
      verb: 'verb',
      main: false,
      label: raw(verb.name),
      why: text('act.why.verb', { stack: verb.stack }),
      off: null,
      tag: verb.destructive ? text('act.tag_destructive') : null,
      dialog: {
        title: text('act.dialog.verb.title', { name: verb.name }),
        lines: [text('act.dialog.verb.what', { name: verb.name, stack: verb.stack })],
        choice: null,
        many: false,
        field: null,
        fields: verb.args.map((arg) => ({ name: arg, label: raw(arg) })),
        ...(verb.destructive ? { typeName: server.name } : {}),
        chosen: null,
        warn: prod ? text('act.dialog.verb.prod') : null,
        dangerous: false,
        confirm: () => text('act.dialog.verb.confirm', { name: verb.name }),
        args: (_choice, _typed, values = {}) => ({
          name: verb.name,
          pairs: verb.args.map((arg) => `${arg}=${values[arg] ?? ''}`),
          ...(verb.destructive ? { confirm: server.name } : {}),
        }),
      },
    }))
}

// The four groups of the canvas, each with its buttons and notes; a group with
// neither is left out. "More" is gone: every button is in sight.
export function serverBoard(known: Known): Board {
  const stacks = known.server.stacks
  const installed = stacks === null ? null : stacks.length > 0
  const product = productActs(known, installed)
  const server = serverActs(known)
  const groups: Board['groups'] = [
    { group: 'product', ...product },
    { group: 'commands', acts: installed === false ? [] : commandActs(known), notes: [] },
    { group: 'server', ...server },
    { group: 'data', acts: dataActs(known, installed), notes: [] },
    { group: 'danger', acts: dangerActs(known, installed), notes: [] },
  ]
  return { groups: groups.filter((g) => g.acts.length + g.notes.length > 0) }
}

const UP = new Set(['running', 'restarting'])
const DOWN = new Set(['exited', 'created', 'dead', 'absent'])

function serviceAct(
  known: Known,
  action: 'restart' | 'stop' | 'start',
  name: string,
  args: Record<string, unknown>,
  container: boolean,
): Act {
  const product = known.server.project.name
  const prod = known.server.role === 'prod'
  const lines: Text[] = [
    text(`act.dialog.${action}.${container ? 'container' : 'stack'}`, { name }),
  ]
  if (action === 'restart' && container) lines.push(text('act.dialog.restart.pause', { product }))
  return {
    id: `${action}-${String(args['stack'])}${container ? `-${String(args['service'])}` : ''}`,
    verb: action,
    main: false,
    label: container ? text(`act.label.${action}`) : text(`act.label.${action}_of`, { name }),
    why: null,
    off: null,
    tag: null,
    dialog: {
      title: text(`act.dialog.${action}.title`, { name }),
      lines,
      choice: null,
      many: false,
      field: null,
      chosen: null,
      warn: action === 'stop' && prod ? text('act.dialog.stop.prod') : null,
      dangerous: false,
      confirm: () => text(`act.dialog.${action}.confirm`, { name }),
      args: () => args,
    },
  }
}

function byState(up: boolean, down: boolean): ('restart' | 'stop' | 'start')[] {
  if (up) return ['restart', 'stop']
  if (down) return ['start']
  return []
}

// The buttons of an entry as a whole (`stack` of the verb is the entry): its
// containers any up -- restart and stop; all down -- start.
export function entryActs(known: Known, entry: Entry): Act[] {
  const services = entry.services
  if (services === null || services.length === 0) return []
  const up = services.some((s) => UP.has(s.state))
  const down = services.every((s) => DOWN.has(s.state))
  return byState(up, down)
    .filter((action) => can(known, action))
    .map((action) => serviceAct(known, action, entry.entry, { stack: entry.entry }, false))
}

// The buttons of one container, by its state; paused or being removed -- none.
export function containerActs(known: Known, entry: Entry, service: Service): Act[] {
  const name = service.service
  return byState(UP.has(service.state), DOWN.has(service.state))
    .filter((action) => can(known, action))
    .map((action) =>
      serviceAct(known, action, name, { stack: entry.entry, service: service.service }, true),
    )
}

// DM-312 (reopened, the machine's DM-322): a container as the search in the
// logs names it, `<entry>:<service>` (the machine's form, v0.1.28).
export function containerOf(entry: string, service: string): string {
  return [entry, service].join(':')
}

// DM-312 (the machine's DM-309): the last lines of one container
// (`logs-tail`). How many -- the person's, the last they typed (this
// browser's); no number in the code.
export function logsAct(known: Known, entry: Entry, service: Service): Act | null {
  if (!can(known, 'logs-tail')) return null
  const name = service.service
  return simple(`logs-${entry.entry}-${name}`, 'logs-tail', text('act.label.logs'), null, {
    title: text('act.dialog.logs.title', { name }),
    lines: [text('act.dialog.logs.what', { name })],
    field: {
      label: text('act.dialog.logs.lines'),
      hint: text('act.dialog.logs.lines_hint'),
      pattern: LINES,
      initial: remembered(LOG_LINES),
      required: true,
    },
    confirm: () => text('act.dialog.logs.confirm'),
    args: (_choice, typed) => {
      remember(LOG_LINES, typed ?? '')
      return { entry: entry.entry, service: name, lines: typed ?? '' }
    },
  })
}

// DM-312: the product's tests on the release that runs (`test`) -- on a test
// server alone: the API gives the button nowhere else (the owner's word 14.12).
export function testAct(known: Known): Act | null {
  if (!can(known, 'test')) return null
  const product = known.server.project.name
  return simple('test', 'test', text('act.label.test'), text('act.why.test', { product }), {
    title: text('act.dialog.test.title', { product }),
    lines: [text('act.dialog.test.what', { product })],
    confirm: () => text('act.dialog.test.confirm'),
  })
}
