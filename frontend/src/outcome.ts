// The outcome of a run in words, by what the machine found (DM-229, board
// "Прогон говорит правду"): what was found and what to do -- read from the
// facts of the verdict's steps (`verify`) and its report, never made up. A
// verb or a fact this does not know gives null: the page says the plain
// outcome ("Всё прошло", "С замечанием"), as before.
//
// What each verb's facts are (machine v0.1.13, contract 2):
// - `doctor`: the report's `doctor_diff` -- what a step would do; the code
//   `fetch_root:fetch` with `ref` -- the branch has code the server has not;
// - `ssl renew`: the step `ssl_renew` -- `cert_expires`, `renew_due`. Whether
//   certbot renewed this time is no fact of v0.1.13 (card DM-231): the phrase
//   says when the certificate ends, not whether it changed;
// - `backup`: the step `backup_scope` -- `{policy: disabled}`, or `dumped` and
//   `no_database`; each `db_dump` -- `{stack, path, bytes}`;
// - `db dump`: its `db_dump`;
// - `self-update`: the step `release` -- `{tag, current}`; `current` -- the box
//   had the tag already.

import type { Text } from './actions'
import { paramsOf } from './codes'
import type { Findings } from './run'

export interface Outcome {
  look: 'ok' | 'half' | 'bad'
  title: Text
  text: Text
  // a way on: the server's page or its passport
  link: { to: 'server' | 'passport'; text: Text } | null
}

const text = (key: string, params?: Record<string, string | number>): Text =>
  params === undefined ? { key } : { key, params }

type FactStep = Findings['steps'][number]

function ok(findings: Findings, name: string): FactStep[] {
  return findings.steps.filter((s) => s.name === name && s.status === 'ok' && s.verify !== null)
}

function str(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}

// The directory of a copy: the path without its file.
function directory(path: string): string {
  const at = path.lastIndexOf('/')
  return at > 0 ? path.slice(0, at) : path
}

export interface Say {
  product: string
  // a moment ("17 февраля 2027") and a size of bytes, as the page shows them
  when: (moment: string) => string
  size: (bytes: number) => string
  // the word of a step of the machine
  step: (name: string) => string
  // DM-238: the words of a code of the machine with its parameters, in the
  // person's language (src/codes.ts); null -- a code no catalog knows
  code: (code: string, params: Record<string, unknown>) => string | null
}

// A red run (DM-238, the live check 29.11): where it stopped and why, in the
// words of the reason's code with its values.
function stopped(findings: Findings, say: Say): Outcome | null {
  const failed = findings.steps.find((s) => s.status === 'failed')
  if (!failed) return null
  const reason = failed.reason
  const code = typeof reason?.['code'] === 'string' ? reason['code'] : null
  const words = code === null || reason === null ? null : say.code(code, paramsOf(reason))
  return {
    look: 'bad',
    title: text('outcome.red.title'),
    text:
      words === null
        ? text('outcome.red.plain', { step: say.step(failed.name) })
        : text('outcome.red.step', { step: say.step(failed.name), reason: words }),
    link: null,
  }
}

function copied(findings: Findings, say: Say): Outcome | null {
  const dumps = ok(findings, 'db_dump')
    .map((s) => s.verify as Record<string, unknown>)
    .filter((f) => typeof f['stack'] === 'string' && typeof f['path'] === 'string')
  if (dumps.length === 0) return null
  const list = dumps
    .map((f) =>
      typeof f['bytes'] === 'number'
        ? `${String(f['stack'])} · ${say.size(f['bytes'])}`
        : String(f['stack']),
    )
    .join(', ')
  return {
    look: 'ok',
    title: text('outcome.copied.title', { list }),
    text: text('outcome.copied.text', { dir: directory(String(dumps[0]?.['path'])) }),
    link: null,
  }
}

export function outcomeOf(
  verb: string | null,
  result: string | null,
  findings: Findings | null,
  say: Say,
): Outcome | null {
  if (findings === null || verb === null || result === null) return null
  if (result === 'red') return stopped(findings, say)
  // DM-344 (the machine v0.1.31): an update with nothing new -- its steps
  // skipped `nothing-new`, said in words, not as a run that did nothing
  if (
    result === 'green' &&
    verb === 'update' &&
    findings.steps.some(
      (step) => step.status === 'skipped' && step.reason?.['code'] === 'nothing-new',
    )
  ) {
    return {
      look: 'ok',
      title: text('outcome.nothing_new.title'),
      text: text('outcome.nothing_new.text'),
      link: null,
    }
  }
  // DM-252 (the machine's DM-250): a green install, update or deploy that
  // changed nothing -- "it stands already"; no `acted` -- a machine before it
  if (
    result === 'green' &&
    ['install', 'update', 'deploy'].includes(verb) &&
    findings.acted !== undefined &&
    findings.acted !== null &&
    findings.acted.length === 0
  ) {
    return {
      look: 'ok',
      title: text('outcome.stood.title'),
      text: text('outcome.stood.text'),
      link: null,
    }
  }
  if (verb === 'doctor') {
    const diff = findings.doctor_diff
    if (diff === null) return null
    const behind = diff.find((d) => d['code'] === 'fetch_root:fetch')
    const ref = str(behind?.['ref'])
    if (behind && ref !== null) {
      return {
        look: 'half',
        title: text('outcome.doctor_behind.title'),
        text: text('outcome.doctor_behind.text', { ref, product: say.product }),
        link: { to: 'server', text: text('outcome.doctor_behind.link') },
      }
    }
    if (diff.length === 0) {
      return {
        look: 'ok',
        title: text('outcome.doctor_clean.title'),
        text: text('outcome.doctor_clean.text'),
        link: null,
      }
    }
    const list = [...new Set(diff.map((d) => say.step(String(d['name']))))].join(', ')
    return {
      look: 'half',
      title: text('outcome.doctor_diff.title'),
      text: text('outcome.doctor_diff.text', { list }),
      link: null,
    }
  }
  if (verb === 'ssl renew') {
    const [renew] = ok(findings, 'ssl_renew')
    const expires = str(renew?.verify?.['cert_expires'])
    if (!renew || expires === null || renew.verify?.['renew_due'] !== false) return null
    // DM-238: the machine says whether it renewed (`renewed`); a machine that
    // does not -- when the certificate ends, nothing more
    const renewed = renew.verify?.['renewed']
    const which = renewed === true ? 'ssl_renewed' : renewed === false ? 'ssl_early' : 'ssl_fine'
    return {
      look: 'ok',
      title: text(`outcome.${which}.title`),
      text: text(`outcome.${which}.text`, { date: say.when(expires) }),
      link: null,
    }
  }
  if (verb === 'backup') {
    const [scope] = ok(findings, 'backup_scope')
    if (!scope) return null
    if (scope.verify?.['policy'] === 'disabled') {
      return {
        look: 'half',
        title: text('outcome.backup_off.title'),
        text: text('outcome.backup_off.text'),
        link: { to: 'passport', text: text('outcome.backup_off.link') },
      }
    }
    const made = copied(findings, say)
    if (made) return made
    const none = scope.verify?.['no_database']
    if (Array.isArray(none) && none.length > 0) {
      return {
        look: 'ok',
        title: text('outcome.no_bases.title'),
        text: text('outcome.no_bases.text'),
        link: null,
      }
    }
    return null
  }
  if (verb === 'db dump') return copied(findings, say)
  if (verb === 'self-update') {
    const [release] = ok(findings, 'release')
    const tag = str(release?.verify?.['tag'])
    if (!release || tag === null) return null
    return release.verify?.['current'] === true
      ? {
          look: 'ok',
          title: text('outcome.machine_stood.title', { tag }),
          text: text('outcome.machine_stood.text'),
          link: null,
        }
      : {
          look: 'ok',
          title: text('outcome.machine_put.title', { tag }),
          text: text('outcome.machine_put.text'),
          link: null,
        }
  }
  return null
}

// The steps of a check in the ladder (DM-229): the machine writes a step of
// `doctor` only when it failed or was skipped; what it found a step would do
// is its report's `doctor_diff` -- each a line of the ladder. Changed by
// DM-238: each with its stack and what differs, its code's words with the
// values the machine gave (`words`; null -- a code no catalog knows).
export function doctorRows(
  findings: Findings | null,
  code: Say['code'] = () => null,
): { stack: string; name: string; code: string; words: string | null }[] {
  return (findings?.doctor_diff ?? []).map((d) => ({
    stack: String(d['stack']),
    name: String(d['name']),
    code: String(d['code']),
    words: code(String(d['code']), paramsOf(d)),
  }))
}

// The facts as text, for the report copied for an LLM: one line a step.
export function factsText(findings: Findings | null): string {
  if (findings === null) return ''
  return findings.steps
    .filter((s) => s.verify !== null)
    .map((s) => '- ' + [s.phase, s.stack, s.name].join('/') + ': ' + JSON.stringify(s.verify))
    .join('\n')
}
