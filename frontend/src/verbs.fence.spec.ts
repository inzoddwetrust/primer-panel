import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

// The fence of the marks of verbs (DM-241, from DM-219): whether a verb
// destroys, writes no verdict, is no button -- the pinned machine says it
// (its registry `VERBS`, DM-198), and the API gives it with each button
// (`name`, `destructive_options`). The page keeps none of them as a literal:
// red at a window made dangerous by a literal `true`, and at a list of verbs
// named as destructive or as without a verdict.

const MARKS = [
  /dangerous:\s*true\b/,
  /\b(DESTRUCTIVE|NO_VERDICT|NOT_A_BUTTON)[A-Z_]*\s*=/,
  /\['(reinstall|destroy)',\s*'(reinstall|destroy)'/,
]

export function marksIn(source: string): string[] {
  const found: string[] = []
  source.split('\n').forEach((line, i) => {
    for (const mark of MARKS) if (mark.test(line)) found.push(`${i + 1}: ${line.trim()}`)
  })
  return found
}

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return files(path)
    return /\.(ts|vue)$/.test(path) && !/\.spec\.ts$|fixtures\.ts$/.test(path) ? [path] : []
  })
}

const SRC = join(process.cwd(), 'src')

describe('the fence of the marks of verbs (DM-241)', () => {
  it('finds no mark of a verb kept by the page', () => {
    const found = files(SRC).flatMap((path) =>
      marksIn(readFileSync(path, 'utf-8')).map((hit) => `${relative(SRC, path)}:${hit}`),
    )
    expect(found).toEqual([])
  })

  it('selftest: planted marks are found, the machine-given mark is not', () => {
    const planted = [
      '      dangerous: true,',
      "const DESTRUCTIVE_VERBS = new Set(['x'])",
      'const NO_VERDICT_VARIANTS = {}',
      "if (['reinstall', 'destroy'].includes(verb)) {}",
      "      dangerous: destroys(known, 'destroy', {}),",
    ].join('\n')
    expect(marksIn(planted)).toEqual([
      '1: dangerous: true,',
      "2: const DESTRUCTIVE_VERBS = new Set(['x'])",
      '3: const NO_VERDICT_VARIANTS = {}',
      "4: if (['reinstall', 'destroy'].includes(verb)) {}",
    ])
  })
})
