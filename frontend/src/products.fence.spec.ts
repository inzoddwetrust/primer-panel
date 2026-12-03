import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

// The fence of the products' names (DM-246, V2; the owner's word: the Panel
// is universal). A product's variables -- `TELEGRAM_BOT_TOKEN` and the like --
// its options and its services are the product's, never the Panel's: the
// page says them as the API gives them, by their paths. Red at a name of the
// form of a variable (two or more parts, `UPPER_SNAKE`) in the Panel's own
// words (texts/<language>.json) or in a string of its code; the machine's
// catalog (texts/codes) is the machine's words and is no part of the fence.
// The Panel's own names of the code -- constants, comments -- are none of it.

const NAME = /\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b/g

// The strings of a source: its comments taken out first.
export function stringsOf(source: string): string[] {
  const bare = source
    .replace(/<!--[\s\S]*?-->/g, '')
    // a directive's value is code of the template, not a string of it
    .replace(/\s(?:v-[\w:.-]+|:[\w.-]+|@[\w.-]+)="[^"]*"/g, ' ')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1')
  const found: string[] = []
  for (const match of bare.matchAll(
    /'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g,
  )) {
    const text = (match[1] ?? match[2] ?? match[3] ?? '').replace(/\$\{[^}]*\}/g, '')
    found.push(text)
  }
  return found
}

export function namesIn(strings: string[]): string[] {
  return strings.flatMap((text) => [...text.matchAll(NAME)].map((m) => m[0]))
}

function words(node: unknown): string[] {
  if (typeof node === 'string') return [node]
  if (node && typeof node === 'object') return Object.values(node).flatMap(words)
  return []
}

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return name === 'codes' ? [] : sources(path)
    return /\.(ts|vue)$/.test(path) && !/\.spec\.ts$|fixtures\.ts$/.test(path) ? [path] : []
  })
}

const SRC = join(process.cwd(), 'src')

describe('the fence of the products names (DM-246, V2)', () => {
  it('finds no name of a variable in the Panel own words', () => {
    for (const language of ['ru', 'en']) {
      const texts = JSON.parse(readFileSync(join(SRC, 'texts', `${language}.json`), 'utf-8'))
      expect(namesIn(words(texts)), language).toEqual([])
    }
  })

  it('finds no name of a variable in a string of the code', () => {
    const found = sources(SRC).flatMap((path) =>
      namesIn(stringsOf(readFileSync(path, 'utf-8'))).map(
        (name) => `${relative(SRC, path)}: ${name}`,
      ),
    )
    expect(found).toEqual([])
  })

  it('selftest: a planted name is found, a constant or a comment is not', () => {
    const planted = [
      "const label = 'Токен: TELEGRAM_BOT_TOKEN'",
      'const REFRESH_MS = 30_000 // a constant of the code, MAX_BYTES too',
      '/* a comment names ZOOM_CLIENT_SECRET */',
      '<!-- and so does EMAIL_MAILGUN_API_KEY -->',
      'const path = `${CONFIG_PATH} answered`',
      '<option v-for="days in TTL_DAYS" :key="days">',
    ].join('\n')
    expect(namesIn(stringsOf(planted))).toEqual(['TELEGRAM_BOT_TOKEN'])
    expect(namesIn(words({ a: { b: 'секрет ZOOM_API_KEY' } }))).toEqual(['ZOOM_API_KEY'])
  })
})
