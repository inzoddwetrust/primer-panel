import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { parse } from 'vue/compiler-sfc'
import { BUILT_IN } from './texts'

// The fence of the visible words (DM-229, the owner's word: every line a
// person sees goes through i18n -- labels, hints, errors, empty states,
// `aria-label`). It reads every template of the page and is red at:
// - a text of the template with a letter in it -- a word typed into the
//   template, not a key of the texts;
// - an attribute a person sees or hears (`aria-label`, `title`, `placeholder`,
//   `alt`, `label`) with a letter in its written value, or bound to a string
//   literal with one.
// And it is red at a key the code asks by its literal (`t('a.b')`) that some
// language has not: the page would show the key itself.
//
// Not words of the interface: the text inside `<pre>` and `<code>` -- a command
// to copy, the machine's codes under "Technical details" (the owner's rule:
// codes only there). What it does not see -- a string built in a script that
// reaches the screen by a variable -- is the review's (the fence's ceiling,
// said in the report).

const SEEN = ['aria-label', 'title', 'placeholder', 'alt', 'label']
const LETTER = /[A-Za-zА-Яа-яЁё]/

interface AstNode {
  type: number
  tag?: string
  content?: unknown
  children?: AstNode[]
  props?: AstProp[]
  loc: { start: { line: number } }
}
interface AstProp {
  type: number
  name: string
  value?: { content: string }
  arg?: { content?: string }
  exp?: { content?: string }
}

// Every word of a template a person would see without the texts.
export function untranslated(source: string): string[] {
  const template = parse(source).descriptor.template
  if (!template?.ast) return []
  const found: string[] = []
  const walk = (node: AstNode, code: boolean): void => {
    if (!code && node.type === 2 && typeof node.content === 'string' && LETTER.test(node.content)) {
      found.push(`${node.loc.start.line}: text "${node.content.trim()}"`)
    }
    for (const prop of node.props ?? []) {
      if (prop.type === 6 && SEEN.includes(prop.name) && LETTER.test(prop.value?.content ?? '')) {
        found.push(`${node.loc.start.line}: ${prop.name}="${prop.value?.content ?? ''}"`)
      }
      const bound = prop.type === 7 && SEEN.includes(prop.arg?.content ?? '')
      const literal = (prop.exp?.content ?? '').trim()
      if (bound && /^(['"`]).*\1$/s.test(literal) && LETTER.test(literal)) {
        found.push(`${node.loc.start.line}: :${prop.arg?.content}=${literal}`)
      }
    }
    const inner = code || node.tag === 'pre' || node.tag === 'code'
    for (const child of node.children ?? []) walk(child, inner)
  }
  walk(template.ast as unknown as AstNode, false)
  return found
}

// The keys asked by their literal, `t('a.b')` and `te('a.b')`.
export function literalKeys(source: string): string[] {
  return [...source.matchAll(/\bt\(\s*'([a-z_][\w-]*(?:\.[\w-]+)+)'/g)].map((m) => m[1] as string)
}

function files(dir: string, ending: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return files(path, ending)
    return path.endsWith(ending) && !path.endsWith('.spec.ts') ? [path] : []
  })
}

function has(texts: unknown, key: string): boolean {
  let at: unknown = texts
  for (const part of key.split('.')) {
    if (typeof at !== 'object' || at === null || !(part in at)) return false
    at = (at as Record<string, unknown>)[part]
  }
  return typeof at === 'string'
}

const SRC = join(process.cwd(), 'src')

describe('the fence of the visible words (DM-229)', () => {
  it('finds no word of a template outside the texts', () => {
    const found = files(SRC, '.vue').flatMap((path) =>
      untranslated(readFileSync(path, 'utf-8')).map((hit) => `${relative(SRC, path)}:${hit}`),
    )
    expect(found).toEqual([])
  })

  it('finds every key asked by its literal in every language', () => {
    const missing: string[] = []
    for (const path of [...files(SRC, '.vue'), ...files(SRC, '.ts')]) {
      for (const key of literalKeys(readFileSync(path, 'utf-8'))) {
        for (const [language, texts] of Object.entries(BUILT_IN)) {
          if (!has(texts, key)) missing.push(`${relative(SRC, path)}: ${language} ${key}`)
        }
      }
    }
    expect(missing).toEqual([])
  })

  it('selftest: a planted word, attribute and binding are found; a key is not mistaken', () => {
    const planted = `<template>
  <main>
    <p>Hello</p>
    <b aria-label="Close"></b>
    <i :title="'Привет'"></i>
    <p>{{ t('a.b') }} · / → 12</p>
    <img :alt="t('a.b')" />
    <input placeholder="  " />
    <pre>curl -fsSL x && bash install.sh <span>run</span></pre>
    <code>exit</code>
    <p>Bye</p>
  </main>
</template>`
    expect(untranslated(planted)).toEqual([
      '3: text "Hello"',
      '4: aria-label="Close"',
      `5: :title='Привет'`,
      '11: text "Bye"',
    ])
    expect(literalKeys(`t('server.until', x) + t('nope') + t(\`w.\${v}\`)`)).toEqual([
      'server.until',
    ])
    expect(has(BUILT_IN.en, 'server.until')).toBe(true)
    expect(has(BUILT_IN.en, 'server.no_such_key')).toBe(false)
    expect(has(BUILT_IN.en, 'server')).toBe(false) // a section is no text
  })
})
