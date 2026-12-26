// DM-344: the update of the product and of one part, by the approved mock-up
// ("Update 1"–"Update 5"). The person chooses a version; the Panel writes it
// into the passport (`product.ref`, or `services.<stack>.version` of a part on
// test) and applies the passport -- one command; `product.ref`, "Change" and a
// separate "Apply" are never shown. What comes with a version is what its
// `declared` says (`services`, the machine v0.1.31): without the field, no
// block. Names are the stacks', as the snapshot and `declared` give them.
import { compareVersions, shortRelease } from './actions'
import { behindHead, newestOf, releaseOf, type Product, type ServiceComponent } from './components'
import { ladder, type Line } from './run'

// One row of the version window.
export interface Choice {
  value: string
  // newest -- the newest version out; current -- what runs now; branch --
  // the newest of the test server's branch
  note: 'newest' | 'current' | 'branch'
  // the branch: its newest commit is not what runs (the box's mirror says)
  fresh?: boolean
  // DM-235: the row chosen when the window opens
  chosen?: boolean
  // DM-235: the moment shown beside it -- a release's tag set, the commit
  // that runs made, the branch's newest commit made; and that commit
  at?: string | null
  commit?: string | null
  // DM-235: a release against a commit that runs -- older (true), newer
  // (false), not known (null: no dates); compared by the dates of the
  // commits, never of the tag (a new tag may be set on old code)
  older?: boolean | null
}

// DM-235: what the repository says of the dates (`GET …/tags` through the
// Panel's GitHub app): each tag -- when it was set and when its commit was
// made; when the commit that runs was made; the branch's newest commit.
export interface Dates {
  tags: Record<string, { tagged_at: string; committed_at: string }>
  running: string | null
  head: { commit: string; committed_at: string } | null
}

const TAG = /^v?\d+(\.\d+)*$/

// The versions of a release, the newest first; what is no version is left out.
export function newestFirst(tags: readonly string[]): string[] {
  return [...new Set(tags.filter((tag) => TAG.test(tag)))].sort((a, b) => compareVersions(b, a))
}

// The version the product runs: its release as the box measured it, short.
export function runningOf(product: Product): string | null {
  return shortRelease(releaseOf(product.release))
}

// The newest version out, when it is newer than what runs; else null.
export function newerOf(product: Product, tags: readonly string[]): string | null {
  const [newest] = newestFirst(tags)
  const running = runningOf(product)
  if (newest === undefined) return null
  if (running !== null && TAG.test(running) && compareVersions(newest, running) <= 0) return null
  return newest === running ? null : newest
}

// The tile's "… is out" (DM-235, delivery 2a): on a tag -- as before, by the
// versions; on a commit -- a release is out only when its commit is newer
// than the one that runs, by the dates of the commits (the window's data);
// with no dates no release is called out.
export function outOf(
  product: Product,
  tags: readonly string[],
  dates: Dates | null,
): string | null {
  const running = runningOf(product)
  if (running === null || TAG.test(running)) return newerOf(product, tags)
  const [newest] = newestFirst(tags)
  const made = newest === undefined ? undefined : dates?.tags[newest]?.committed_at
  const runs = dates?.running
  if (!made || !runs) return null
  return Date.parse(made) > Date.parse(runs) ? (newest ?? null) : null
}

// Whether the tile may say "Up to date" (DM-235, delivery 2a): on a commit
// with a release out and no dates the Panel does not know -- neither "out"
// nor "up to date", only when it was installed.
export function comparedOf(
  product: Product,
  tags: readonly string[],
  dates: Dates | null,
): boolean {
  const running = runningOf(product)
  if (running === null || TAG.test(running)) return true
  const [newest] = newestFirst(tags)
  if (newest === undefined) return true
  return Boolean(dates?.tags[newest]?.committed_at && dates?.running)
}

// The rows of the product's window: the newest, the one that runs, and on a
// test server the newest of its branch (mock-up "Update 2").
// Changed by DM-235 (the owner found it on 21.12): no going back unsaid. On a
// server that runs a commit (of a branch, or a commit itself) the newest
// release may be older code -- it is compared by the dates of the commits,
// and with no dates it is not called newer; the window opens on the branch's
// newest (a branch) or on what runs (a commit), a release only on a tag.
export function productChoices(
  product: Product,
  tags: readonly string[],
  branch: string | null,
  dates: Dates | null = null,
): Choice[] {
  const rows: Choice[] = []
  const running = runningOf(product)
  const onTag = running !== null && TAG.test(running)
  const [newest] = newestFirst(tags)
  const ofTag = (tag: string) => dates?.tags[tag] ?? null
  if (onTag) {
    const newer = newerOf(product, tags)
    if (newer !== null) {
      rows.push({ value: newer, note: 'newest', at: ofTag(newer)?.tagged_at, older: false })
    }
  } else if (newest !== undefined) {
    const made = ofTag(newest)?.committed_at
    const runs = dates?.running
    const older = made && runs && running !== null ? Date.parse(made) < Date.parse(runs) : null
    rows.push({ value: newest, note: 'newest', at: ofTag(newest)?.tagged_at, older })
  }
  if (running !== null) {
    const at = onTag ? ofTag(running)?.tagged_at : dates?.running
    rows.push({ value: running, note: 'current', at })
  }
  // a branch, not a version: its newest commit (a tag is in the rows above)
  if (branch !== null && !TAG.test(branch)) {
    rows.push({
      value: branch,
      note: 'branch',
      fresh: behindHead(releaseOf(product.release), product.remote),
      at: dates?.head?.committed_at,
      commit: dates?.head?.commit.slice(0, 7),
    })
  }
  const first =
    product.kind === 'branch'
      ? rows.find((row) => row.note === 'branch')
      : !onTag
        ? rows.find((row) => row.note === 'current')
        : undefined
  const chosen = first ?? rows.find((row) => row.note === 'newest') ?? rows[0]
  if (chosen) chosen.chosen = true
  return rows
}

// A part's rows (the dispatcher: `newest` and the one that runs, two rows).
export function partChoices(service: ServiceComponent): Choice[] {
  const running = releaseOf(service.release)
  const rows: Choice[] = []
  // the newest of the form X.Y.Z, not what runs (DM-326, Р5)
  const newest = newestOf(service)
  if (newest !== null) rows.push({ value: newest, note: 'newest', chosen: true })
  if (running !== null) rows.push({ value: running, note: 'current', chosen: newest === null })
  return rows
}

// What a version installs, as its `declared` says (the machine v0.1.31):
// `locked` -- the version of its lock, `installed` -- what stands, or null.
export interface DeclaredService {
  stack: string
  locked: string
  installed: string | null
}

export interface Comes {
  // a part that changes: from what stands to the version's lock
  changes: { stack: string; from: string | null; to: string }[]
  // the parts that stay as they are
  stay: string[]
  // a part the version puts below what stands: the yellow warning
  back: { stack: string; from: string; to: string }[]
}

const bare = (version: string) => version.replace(/^v/, '')

export function comesWith(services: readonly DeclaredService[] | null | undefined): Comes | null {
  if (services === undefined || services === null) return null // the machine says nothing of it
  const found: Comes = { changes: [], stay: [], back: [] }
  for (const service of services) {
    const { stack, locked, installed } = service
    if (installed !== null && bare(installed) === bare(locked)) found.stay.push(stack)
    else if (installed !== null && compareVersions(locked, installed) < 0)
      found.back.push({ stack, from: bare(installed), to: bare(locked) })
    else
      found.changes.push({ stack, from: installed === null ? null : bare(installed), to: locked })
  }
  return found
}

// --- the update going ---------------------------------------------------------

export interface StepRow {
  key: string
  name: string
  // done -- finished ok or skipped; now -- running; failed -- it failed
  state: 'done' | 'now' | 'failed'
  reason: Record<string, unknown> | null
  // "step N of M" of the main phase, where the machine says it (its DM-250)
  index?: number
  total?: number
  // how long it took, in seconds, where the machine said it
  took?: number
}

// The steps of the run as its journal goes (mock-up "Update 3"): each in its
// word, by its `step:<name>` code.
export function stepsOf(lines: readonly Line[]): StepRow[] {
  const said = new Map<string, { index?: number; total?: number }>()
  for (const line of lines) {
    if (line.event !== 'step_started') continue
    const key = `${String(line['phase'])}/${String(line['stack'])}/${String(line['name'])}/${String(line['order'])}`
    const index = line['index']
    const total = line['total']
    said.set(key, {
      ...(typeof index === 'number' ? { index } : {}),
      ...(typeof total === 'number' ? { total } : {}),
    })
  }
  return ladder(lines).map((step) => ({
    ...(said.get(step.key) ?? {}),
    key: step.key,
    name: step.name,
    ...(typeof step.duration_s === 'number' ? { took: step.duration_s } : {}),
    state: step.status === 'running' ? 'now' : step.status === 'failed' ? 'failed' : 'done',
    reason:
      typeof step.reason === 'object' && step.reason !== null
        ? (step.reason as Record<string, unknown>)
        : null,
  }))
}

// The step that runs now: its number -- the machine's, or among the steps so
// far -- and of how many, where the machine says the total.
export function stepNow(
  steps: readonly StepRow[],
): { at: number; of: number | null; name: string } | null {
  const at = steps.findIndex((step) => step.state === 'now')
  const step = steps[at]
  if (step === undefined) return null
  return { at: step.index ?? at + 1, of: step.total ?? null, name: step.name }
}

// How far the update is, 0..1, by the machine's "step N of M": the steps
// before the one that runs, and half of it. Null -- the machine named no
// total: the bar says only that it goes.
export function progressOf(steps: readonly StepRow[]): number | null {
  const now = stepNow(steps)
  if (now === null || now.of === null || now.of <= 0) return null
  return Math.min(1, Math.max(0, (now.at - 0.5) / now.of))
}

// --- the result ---------------------------------------------------------------

export const NOTHING_NEW = 'nothing-new'

export interface StepFact {
  stack?: string
  name: string
  status: string
  reason?: Record<string, unknown> | null
}

export interface Result {
  // done -- updated; nothing -- the version already ran (`nothing-new`, the
  // machine v0.1.31); stopped -- red: nothing changed
  look: 'done' | 'nothing' | 'stopped'
  // the reason of a stop: the code of the first failed step and its params
  code: string | null
  params: Record<string, unknown>
  // the part (stack) the failed step is of: "Add the setting" opens its block
  stack?: string | null
}

function codeOf(reason: Record<string, unknown> | null | undefined): string | null {
  const code = reason?.['code']
  return typeof code === 'string' ? code : null
}

export function resultOf(result: string, steps: readonly StepFact[]): Result {
  if (result !== 'green') {
    const failed = steps.find((step) => step.status === 'failed')
    const params = { ...(failed?.reason ?? {}) }
    delete params['code']
    return {
      look: 'stopped',
      code: codeOf(failed?.reason) ?? null,
      params,
      stack: failed?.stack ?? null,
    }
  }
  const skipped = steps.filter((step) => step.status === 'skipped')
  if (skipped.length > 0 && skipped.some((step) => codeOf(step.reason) === NOTHING_NEW)) {
    return { look: 'nothing', code: NOTHING_NEW, params: {} }
  }
  return { look: 'done', code: null, params: {} }
}

// An update the page follows: of what, from and to which version, its run
// once the server took it, its steps so far, and how it ended.
export interface Going {
  subject: string
  from: string | null
  to: string
  command: string | null
  run: string | null
  steps: StepRow[]
  result: Result | null
}
