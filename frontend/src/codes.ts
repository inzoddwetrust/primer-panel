// The words of the machine's codes (DM-238): the catalog of the pinned
// machine, exported to texts/codes/en.json by a test of the backend, and the
// same keys in every other language (texts/codes/<language>.json). A code
// with its parameters -- a step's reason, a check's finding -- is said here
// as the machine would say it in that language: a list of words as a shell
// reads it, a moment of a step by `@at`, a parameter the machine left empty
// by `@null:<name>`, an empty list by `@empty`. The templates are the
// machine's own `{name}` form; vue-i18n does not compile them (its `@` and `|`
// would break them).

type Catalog = Record<string, string>

import { BUILT_IN, LANGUAGE, type Texts } from './texts'

const FILES = import.meta.glob<Catalog>('./texts/codes/*.json', { eager: true, import: 'default' })

export const CODES: Readonly<Record<string, Catalog>> = Object.fromEntries(
  Object.entries(FILES).map(([path, catalog]) => [
    path.replace(/^\.\/texts\/codes\//, '').replace(/\.json$/, ''),
    catalog,
  ]),
)

const SAFE = /^[A-Za-z0-9@%+=:,./_-]+$/

// One word as a shell reads it (Python's shlex.quote).
function quote(word: string): string {
  if (word === '') return "''"
  return SAFE.test(word) ? word : "'" + word.split("'").join("'\"'\"'") + "'"
}

function present(catalog: Catalog, name: string, value: unknown): string {
  if (value === null || value === undefined) return catalog[`@null:${name}`] ?? ''
  if (Array.isArray(value)) {
    return value.length === 0
      ? (catalog['@empty'] ?? '')
      : value.map((v) => quote(String(v))).join(' ')
  }
  if (typeof value === 'object') {
    const fields = value as Record<string, unknown>
    return fill(catalog['@at'] ?? '', (key) => String(fields[key] ?? ''))
  }
  return String(value)
}

// The template filled as Python's `str.format` fills it (the machine's own
// form): `{name}`, `{name!r}` -- the value as Python's repr of a string
// (in quotes) -- and `{{` `}}` for a brace itself.
function fill(template: string, value: (name: string) => string): string {
  return template.replace(
    /\{\{|\}\}|\{([a-z_]+)(!r)?\}/g,
    (whole, name?: string, repr?: string) => {
      if (whole === '{{') return '{'
      if (whole === '}}') return '}'
      const said = value(name ?? '')
      if (!repr) return said
      return said.includes("'") && !said.includes('"') ? '"' + said + '"' : "'" + said + "'"
    },
  )
}

// DM-323 (the rest): the warning of every step for a check the passport turns
// off (FIX2 DM-309) -- the plan gives each step `<step>:check-off` and
// `<step>:check-off-saw` with the machine's one text (`pridem/plan.py`,
// CHECK_OFF_TEXT, CHECK_OFF_SAW_TEXT), so the catalog's export has none.
// Their words are the Panel's own texts (`check_off.*`), in each language.
function checkOff(language: string, which: string): string | undefined {
  const texts = (BUILT_IN as Record<string, Texts>)[language] ?? BUILT_IN[LANGUAGE]
  return which === 'check-off' ? texts.check_off.off : texts.check_off.saw
}

function templateOf(language: string, catalog: Catalog, code: string): string | undefined {
  const own = catalog[code]
  if (own !== undefined) return own
  const local = /^[a-z][a-z0-9_]*:(check-off(?:-saw)?)$/.exec(code)
  return local ? checkOff(language, local[1]!) : undefined
}

// The words of `code` with its parameters in `language` (or English, when a
// language has no file of codes); null -- a code no catalog knows.
export function codeText(
  language: string,
  code: string,
  params: Record<string, unknown>,
): string | null {
  const catalog = CODES[language] ?? CODES['en'] ?? {}
  const template = templateOf(language in CODES ? language : 'en', catalog, code)
  if (template === undefined) return null
  return fill(template, (name) => present(catalog, name, params[name]))
}

// The parameters of a reason or a finding: everything but what names it.
export function paramsOf(item: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(item)) {
    if (!['code', 'what', 'stack', 'name'].includes(key)) out[key] = value
  }
  return out
}
