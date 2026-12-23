import { codeText } from './codes'

// The one dictionary of the page (DM-221): every internal name the API gives
// -> the key of its word in texts/<language>.json (`w.*`). A person reads no
// internal code: a code shows only under "Technical details". The tests hold
// these tables written out.

// The verbs of the machine, as a button (`w.verb.<verb>.do`) and as a line of
// the history (`w.verb.<verb>.done`). An unknown verb shows its own name.
export const VERBS = [
  'deploy',
  'rollback',
  'restart',
  'start',
  'stop',
  'install',
  'update',
  'verb',
  'doctor',
  'status',
  'self-update',
  'ssl',
  'gc',
  'backup',
  'db',
  'seed',
  'reinstall',
  'destroy',
  'register',
  'check',
  'version',
  'state',
  'report',
  'logs',
  // DM-312 (the machine's DM-309): the buttons of the logs, the tests, the
  // keys and the stop of a run
  'test',
  'key-check',
  'logs-find',
  'logs-tail',
  'stop-run',
  // DM-377: the key a run waits for, looked at now
  'key-look',
  // DM-325 (the pin v0.1.28, the machine's DM-324): what a version declares
  'declared',
  // DM-328: a backup put back (the machine's `restore`)
  'restore',
] as const

// The verbs a run is named by besides VERBS (contract 2 header and verdict
// `verb`): an action of a verb -- "ssl renew", "db reset" -- and the agent's
// installation (DM-221 fix 2). Their key has an underscore for the space.
export const RUN_VERBS = [
  'ssl renew',
  'ssl status',
  'db dump',
  'db restore',
  'db reset',
  'db migrate',
  'db connect',
  'agent install',
] as const

type T = (key: string, values?: Record<string, unknown>) => string
type Te = (key: string) => boolean

// A verb as a word (`do` -- a button, `done` -- a line of the history):
// a verb of the dictionary, "ssl renew" by its own key, another word of a
// known verb by that verb, anything else -- a project's command by its name.
// Never the key itself on the screen.
export function verbWord(verb: string, part: 'do' | 'done', t: T, te: Te): string {
  const own = `w.verb.${verb.split(' ').join('_')}.${part}`
  if (te(own)) return t(own)
  const first = `w.verb.${verb.split(' ')[0]}.${part}`
  if (verb.includes(' ') && te(first)) return t(first)
  return t('w.verb_other', { name: verb })
}

export function isKnownVerb(verb: string): boolean {
  return (VERBS as readonly string[]).includes(verb)
}

// The words of a step of the machine (changed by DM-241, the live check of
// v0.1.5): its title as the pinned machine names it for a person
// (`Step.title`, exported to texts/codes as `step:<name>` and said in every
// language there); the Panel keeps no list of steps of its own. A step the
// pinned machine does not name (a newer machine's) -- its own name.
export function stepWord(name: string, locale: string): string {
  return codeText(locale, `step:${name}`, {}) ?? name
}

export const ROLES = ['test', 'prod', 'preview'] as const
export const RESULTS = ['green', 'red', 'incomplete'] as const
export const REASONS = [
  'no-heartbeat',
  'verdict-unverified',
  'verdict-red',
  'service-unhealthy',
  'machine-behind',
  'ssl-due',
] as const

// The look of a result: the ring of the canvas (ok / half / bad).
export function ringOf(result: string | null | undefined): 'ok' | 'half' | 'bad' | 'run' {
  if (result === 'green') return 'ok'
  if (result === 'incomplete') return 'half'
  if (result === 'red') return 'bad'
  return 'run'
}

// A size in bytes as the canvas writes it: "13 ГБ", "1,6 ГБ".
// A size of bytes as the page shows it (DM-229): megabytes with one decimal,
// kilobytes, or bytes; a megabyte is 1024 * 1024 bytes, as the box counts.
export function sizeOf(bytes: number, t: T, locale: string): string {
  const number = (n: number) =>
    n.toLocaleString(locale, { maximumFractionDigits: 1, minimumFractionDigits: 0 })
  if (bytes >= 1024 * 1024) return t('act.size.mb', { n: number(bytes / (1024 * 1024)) })
  if (bytes >= 1024) return t('act.size.kb', { n: number(bytes / 1024) })
  return t('act.size.b', { n: bytes })
}

export function gigabytes(bytes: number, locale: string): string {
  const value = bytes / 1024 ** 3
  const digits = value >= 10 ? 0 : 1
  return new Intl.NumberFormat(locale, {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(value)
}

// The permissions of a project in the canvas' order (`w.perm.<p>.title`,
// `.hint`, `.short` -- the box of a right, the head of a column).
export const PERMISSIONS = [
  'deploy_test',
  'deploy_prod',
  'seeds',
  'db',
  'passport',
  'servers',
  'project_verbs',
  'people',
  'destructive',
] as const

export function byCanvas(permissions: readonly string[]): string[] {
  const order = PERMISSIONS as readonly string[]
  const at = (p: string) => (order.includes(p) ? order.indexOf(p) : order.length)
  return [...permissions].sort((a, b) => at(a) - at(b))
}
