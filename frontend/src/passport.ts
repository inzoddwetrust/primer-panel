// A server's passport as the API gives it (DM-158; changed by DM-246: from
// the Panel's own base, its copy in GitHub said beside it). Changed by DM-310
// (the owner's word 08.12, 09.12: secrets in the open): each secret with its
// value. The page
// holds no rule of the passport: the API checks every edit with the machine's
// loader; here are only the types and how a typed value goes back as JSON.

import { codeText, paramsOf } from './codes'
import type { Me } from './stores/me'

export interface Field {
  path: string[]
  value: unknown
}

// DM-246: ``empty`` -- the passport names the secret, its value is not
// typed in the Panel yet
export type SecretState = 'set' | 'switched_off' | 'empty'

export interface Secret {
  stack: string
  key: string
  state: SecretState
  // DM-310: the value, in the open; null -- none kept
  value?: string | null
}

export interface TlsPart {
  key: 'cert' | 'key'
  state: SecretState
  value?: string | null
}

// Changed by DM-246: by the version the server took from the Panel.
export interface Applied {
  version: number | null
  state: 'applied' | 'pending' | 'unknown'
}

// DM-246: the copy in GitHub (primer-ops) -- the version it holds, behind or
// not, the words of its last refusal and its next try.
export interface Copy {
  version: number | null
  behind: boolean
  error: string | null
  next_at: string | null
}

export interface Shown {
  state: 'ready' | 'invalid'
  // changed by DM-246: the version an edit is asked on
  base: number
  version: number
  fields: Field[]
  secrets: Secret[]
  tls: TlsPart[]
  rules: { path: string[]; rule: string }[]
  problems: string[]
  apply: Applied
  copy: Copy
  // DM-246: the name of the GitHub repository of the copies
  store: string
  panel_key: string
  // DM-244: secrets the machine found missing, as <stack>.<KEY>
  missing?: string[]
  // DM-323: every check of the machine, a switch of `policies.checks`
  checks?: Check[]
}

// DM-323 (FIX2 DM-309): a check of the machine -- what it holds (null: a name
// of the passport the machine does not know) and whether it is on.
export interface Check {
  name: string
  holds: string | null
  on: boolean
}

// Changed by DM-246: the passport is the Panel's -- none yet, one whose move
// from GitHub failed (and why), or one whose secrets the Panel's key no
// longer opens.
export type Passport =
  | Shown
  | { state: 'absent'; panel_key: string; store: string }
  | { state: 'not-moved'; said: string; panel_key: string; store: string }
  | { state: 'unread'; version: number; panel_key: string }

export interface Edited {
  version: number
}

export function shown(passport: Passport | null): passport is Shown {
  return passport?.state === 'ready' || passport?.state === 'invalid'
}

// Edits and "apply" are the permission `passport` of the server's project
// (PRIMER-PANEL-TZ-1); the superadmin holds every permission. The API is the
// truth: a refusal still shows.
export function mayEdit(me: Me | null, projectId: string): boolean {
  if (!me) return false
  if (me.is_superadmin) return true
  return me.projects.some(
    (access) => access.project.id === projectId && access.permissions.includes('passport'),
  )
}

export type Kind = 'string' | 'number' | 'boolean' | 'json'

// How a field is typed: by the JSON type of the value it has now.
export function kindOf(value: unknown): Kind {
  if (typeof value === 'string') return 'string'
  if (typeof value === 'number') return 'number'
  if (typeof value === 'boolean') return 'boolean'
  return 'json'
}

// The text of a field's input as its value goes; a JSON that does not
// parse, or a number that is none, throws -- nothing is sent.
export function valueOf(kind: Kind, text: string, checked: boolean): unknown {
  if (kind === 'string') return text
  if (kind === 'boolean') return checked
  if (kind === 'number') {
    const found = Number(text)
    if (text.trim() === '' || !Number.isFinite(found)) throw new Error('not a number')
    return found
  }
  return JSON.parse(text) as unknown
}

// The text a field's input starts with.
export function textOf(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

export function dotted(path: string[]): string {
  return path.join('.')
}

export function short(commit: string | null): string {
  return commit ? commit.slice(0, 7) : ''
}

// The text of the rule of a field that is not obvious (TZ §19 p.1), or null.
export function ruleOf(passport: Shown, path: string[]): string | null {
  const found = passport.rules.find((rule) => dotted(rule.path) === dotted(path))
  return found ? found.rule : null
}

// A secret's value with a space, a tab or a line break in it (DM-323): kept as
// typed -- never a refusal -- and warned of, in its window and on the page.
export function spaced(value: string | null | undefined): boolean {
  return typeof value === 'string' && /[ \t\r\n]/.test(value)
}

// --- DM-323: what a version of the product declares (the machine's
// `declared`, DM-324): its domains, options, parameters, secrets, commands.
export interface ProductVerb {
  stack: string
  name: string
  args: string[]
  roles: string[] | null
  destructive: boolean
}

export interface DeclaredFact {
  ref: string
  commit: string | null
  domains: { name: string; stack: string; when: string | null }[]
  options: { name: string; required: boolean }[]
  asked: { stack: string; key: string; when: string | null }[]
  params: { stack: string; key: string; when: string | null }[]
  verbs: ProductVerb[]
  // DM-344 (the machine v0.1.32): each service of the ref's lock the box
  // installs -- the version the lock pins, the one the box runs (null --
  // none), without `v`; a box before it says nothing (absent or null)
  services?: { stack: string; locked: string; installed: string | null }[] | null
}

export interface Declared {
  ref: string
  state: 'read' | 'reading' | 'unavailable' | 'absent'
  fact: DeclaredFact | null
  run_id: string | null
  // DM-380: a branch's fact held is read anew -- the command followed, how it
  // goes, and why it did not (the machine's reason, or the command's state)
  again?: Again | null
}

export interface Again {
  command_id: string | null
  state: 'reading' | 'read' | 'failed'
  why: { code: string; [param: string]: unknown } | null
}

// DM-380: a ref that may move -- neither a release (`vX.Y.Z`, `X.Y.Z`) nor
// a whole commit; whether it is a branch of a test server is the API's word
// (prod and preview stand on a tag).
const RELEASE = /^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/
const WHOLE_COMMIT = /^[0-9a-f]{40}$/
export function mayMove(ref: string): boolean {
  return !RELEASE.test(ref) && !WHOLE_COMMIT.test(ref)
}

// DM-380: what the API is asked of a version -- a page opening asks a ref
// that may move `fresh` (a branch's fact held is read anew), and follows that
// reading by its command (nothing more queued); else as before.
export function askOf(
  ref: string,
  opening: boolean,
  last: Declared | null,
): Record<string, unknown> {
  const again = last?.ref === ref ? last.again : null
  if (!opening && again?.state === 'reading' && again.command_id !== null)
    return { ref, follow: again.command_id }
  return opening && mayMove(ref) ? { ref, fresh: true } : { ref }
}

// DM-380: why a reading anew did not go, in `language` -- the machine's
// reason in its words, or the state of a command that did not run; one
// logic for the passport's page and the update's window.
export function whyOf(why: Again['why'], t: (key: string) => string, language: string): string {
  if (why === null) return ''
  const command = /^command-(refused|expired|canceled)$/.exec(why.code)
  if (command) {
    const refusal =
      typeof why['refusal'] === 'string'
        ? codeText(language, 'refused/' + why['refusal'], {})
        : null
    const said = t(`passport.declared.why.${command[1]}`)
    return refusal ? `${said}: ${refusal}` : said
  }
  if (why.code === 'unavailable') return t('passport.declared.why.unavailable')
  return codeText(language, why.code, paramsOf(why)) ?? why.code
}

// DM-380: the page asks again while a reading goes: the first one, or the
// reading anew of a branch.
export function goesOn(found: Declared | null): boolean {
  return found?.state === 'reading' || found?.again?.state === 'reading'
}

// A field the version declares and the passport has not: empty, with its
// button.
export interface Wanted {
  kind: 'domain' | 'option' | 'param' | 'secret'
  path: string[]
  when: string | null
  required: boolean
}

function optionsOf(passport: Shown): string[] {
  const found = passport.fields.find((f) => dotted(f.path) === 'options')?.value
  return Array.isArray(found) ? found.map((o) => String(o)) : []
}

function has(passport: Shown, path: string[]): boolean {
  return passport.fields.some((f) => dotted(f.path) === dotted(path))
}

// What the version declares and the passport lacks, in the order of the fact.
export function wanted(passport: Shown, fact: DeclaredFact): Wanted[] {
  const options = optionsOf(passport)
  const secrets = new Set(passport.secrets.map((s) => `${s.stack}.${s.key}`))
  return [
    ...fact.domains
      .filter((d) => !has(passport, ['domains', d.name]))
      .map((d) => ({
        kind: 'domain' as const,
        path: ['domains', d.name],
        when: d.when,
        required: d.when === null,
      })),
    ...fact.options
      .filter((o) => !options.includes(o.name))
      .map((o) => ({
        kind: 'option' as const,
        path: ['options', o.name],
        when: null,
        required: o.required,
      })),
    ...fact.params
      .filter((p) => !has(passport, ['params', p.stack, p.key]))
      .map((p) => ({
        kind: 'param' as const,
        path: ['params', p.stack, p.key],
        when: p.when,
        required: p.when === null,
      })),
    ...fact.asked
      .filter((a) => !secrets.has(`${a.stack}.${a.key}`))
      .map((a) => ({
        kind: 'secret' as const,
        path: ['asked', a.stack, a.key],
        when: a.when,
        required: a.when === null,
      })),
  ]
}

// What the passport has and the version does not read: dotted paths --
// `domains.<name>`, `options.<name>`, `params.<stack>.<key>`,
// `asked.<stack>.<key>`.
export function unread(passport: Shown, fact: DeclaredFact): Set<string> {
  const found = new Set<string>()
  const domains = new Set(fact.domains.map((d) => d.name))
  const options = new Set(fact.options.map((o) => o.name))
  const params = new Set(fact.params.map((p) => `${p.stack}.${p.key}`))
  const asked = new Set(fact.asked.map((a) => `${a.stack}.${a.key}`))
  for (const field of passport.fields) {
    const [root, a, b] = field.path
    if (root === 'domains' && a !== undefined && field.path.length === 2 && !domains.has(a)) {
      found.add(dotted(field.path))
    }
    if (root === 'params' && field.path.length === 3 && !params.has(`${a}.${b}`)) {
      found.add(dotted(field.path))
    }
  }
  for (const option of optionsOf(passport)) {
    if (!options.has(option)) found.add(`options.${option}`)
  }
  for (const secret of passport.secrets) {
    if (!asked.has(`${secret.stack}.${secret.key}`)) {
      found.add(`asked.${secret.stack}.${secret.key}`)
    }
  }
  return found
}
