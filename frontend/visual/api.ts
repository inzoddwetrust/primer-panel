import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import type { Page, Route } from '@playwright/test'

// The Panel's API, answered from a fixture (FIX DM-344): every address the
// server's page asks has its answer in the `World`; an address no answer is
// written for is kept in `unknown` -- the probe fails on it, so a request the
// page starts to make is seen at once. A run's stream is a stand-in
// EventSource that says the lines and the status the fixture holds.

export const ORIGIN = 'https://api.panel.test'
export const SERVER_ID = '11111111-2222-4333-8444-555555555555'
// the moment every picture is taken at (UTC)
export const NOW = '2026-12-21T09:00:00Z'

export type Json = unknown
// an answer of its own status: `{ status: 404 }` and the like
export interface Refusal {
  status: number
  class?: string
  message?: string
  beside?: Record<string, Json>
}
export function refusal(value: Json): value is Refusal {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { status?: unknown }).status === 'number'
  )
}

export interface World {
  me: Json
  // the server's head; 'never' -- the API does not answer (the page loads)
  server: Json | Refusal | 'never'
  runs: Json[]
  commands: Json[]
  // a command by its id (the page follows it)
  command: Record<string, Json>
  keyWait: Json
  verbs: Json[]
  releases: Json
  copies: Json[]
  passport: Json
  // GET .../declared -- the installed version; POST by the ref asked
  declared: Json
  declaredOf: Record<string, Json>
  tags: Json
  changes: Json
  // the answer of POST .../passport/apply
  apply: Json | Refusal
  auto: Json | Refusal
  backups: Json
  connect: Json
  // a run's page by its id, and what its stream says
  run: Record<string, Json>
  stream: Record<string, { lines: Json[]; status?: string }>
  // once the page read the page of a run that ended: what the API says then
  after?: Partial<Pick<World, 'changes' | 'server' | 'runs'>>
  // the lines of each stack's warnings this browser has seen already (the
  // window of new warnings stays shut); null -- none seen
  seen: Record<string, string[]> | null
  // the answers of the other pages, by `METHOD /address` in full (the fleet,
  // the projects, the people): looked at before everything else
  extra?: Record<string, Json | Refusal>
}

const json = (route: Route, body: Json, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

function answer(route: Route, value: Json | Refusal): Promise<void> {
  if (refusal(value)) {
    return json(
      route,
      {
        error: { class: value.class ?? 'not_found', message: value.message ?? 'refused' },
        ...(value.beside ?? {}),
      },
      value.status,
    )
  }
  return json(route, value)
}

export interface Mounted {
  // the addresses asked that the fixture has no answer for
  unknown: string[]
  // what the page sent that changes something: `POST /…`, with its body
  sent: { method: string; path: string; body: Json }[]
  // the errors of the page itself
  errors: string[]
}

const FONTS = createRequire(import.meta.url).resolve('@fontsource/dejavu-mono/package.json')
const face = (weight: number): string => {
  const file = FONTS.replace('package.json', `files/dejavu-mono-latin-${weight}-normal.woff2`)
  const data = readFileSync(file).toString('base64')
  return `@font-face{font-family:ProbeMono;font-weight:${weight};src:url(data:font/woff2;base64,${data}) format('woff2')}`
}
const MONO = `${face(400)}${face(700)}:root,body,#app,.p{--mono:ProbeMono,monospace !important}code,pre,kbd,samp{font-family:ProbeMono,monospace}`

// The language of the pictures: English is compared with the approved ones;
// with PANEL_LANGUAGE=ru the same screens are shown in Russian -- written
// under `ru-` with SHOTS, and held to "nothing spills" either way.
export const SPOKEN = process.env['PANEL_LANGUAGE'] === 'ru' ? 'ru' : 'en'
export const shotName = (name: string): string => (SPOKEN === 'en' ? name : `${SPOKEN}-${name}`)

// What spills on the page: a text wider than the window, a line of a button,
// a tile or a mark that does not fit it, a child past the edge of its card.
export async function spills(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = []
    const say = (el: Element, why: string) =>
      out.push(
        `${why}: <${el.tagName.toLowerCase()} class="${el.className}"> ${(el.textContent ?? '').trim().slice(0, 60)}`,
      )
    const wide = document.documentElement.clientWidth
    if (document.documentElement.scrollWidth > wide + 1) out.push('the page scrolls sideways')
    const scrolled = (el: Element): boolean => {
      for (let at: Element | null = el; at; at = at.parentElement) {
        const flow = getComputedStyle(at).overflowX
        if (flow === 'auto' || flow === 'scroll') return true
      }
      return false
    }
    for (const el of document.querySelectorAll('body *')) {
      if (!(el instanceof HTMLElement) || el.closest('pre, .sr') || scrolled(el)) continue
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0) continue
      const own = [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent ?? '').trim())
      if (own && box.right > wide + 1) say(el, 'past the window')
      if (
        el.matches('button, .btn, .atile, .ptile, .pill, th, .stat, .lk') &&
        el.scrollWidth > el.clientWidth + 1
      )
        say(el, 'does not fit itself')
      const card = el.parentElement?.closest(
        '.modal, .pcard, .ptile, .atile, .box, .strip, .inside',
      )
      if (own && card && box.right > card.getBoundingClientRect().right + 1)
        say(el, 'past its card')
    }
    return out
  })
}

export async function mount(page: Page, world: World): Promise<Mounted> {
  const mounted: Mounted = { unknown: [], sent: [], errors: [] }
  let ended = false
  page.on('pageerror', (error) => mounted.errors.push(`pageerror: ${error.message}`))
  page.on('console', (message) => {
    if (message.type() === 'error') mounted.errors.push(`console: ${message.text()}`)
  })

  await page.clock.setFixedTime(new Date(NOW))
  // one mono font on every machine: the page's own is the system's, which
  // differs between this machine and the CI's
  await page.addInitScript((css) => {
    document.addEventListener('DOMContentLoaded', () => {
      const style = document.createElement('style')
      style.textContent = css
      document.head.append(style)
    })
  }, MONO)
  await page.addInitScript(
    ({ streams, seen, serverId, spoken }) => {
      localStorage.setItem('panel.language', spoken)
      for (const [stack, lines] of Object.entries(seen ?? {})) {
        localStorage.setItem(`panel.warnings.${serverId}.${stack}`, JSON.stringify(lines))
      }
      type Listener = (event: { data: string }) => void
      class FakeSource {
        private listeners = new Map<string, Listener[]>()
        constructor(url: string) {
          const run = decodeURIComponent(url.split('/runs/')[1] ?? '')
          const said = streams[run]
          if (!said) return
          setTimeout(() => {
            for (const line of said.lines) this.say('line', line)
            if (said.status) this.say('status', { status: said.status })
          }, 0)
        }
        private say(type: string, data: unknown): void {
          for (const listener of this.listeners.get(type) ?? []) {
            listener({ data: JSON.stringify(data) })
          }
        }
        addEventListener(type: string, listener: Listener): void {
          this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener])
        }
        close(): void {
          this.listeners.clear()
        }
      }
      ;(window as unknown as { EventSource: unknown }).EventSource = FakeSource
    },
    { streams: world.stream, seen: world.seen, serverId: SERVER_ID, spoken: SPOKEN },
  )

  await page.route('**/config.json', (route) => json(route, { apiBaseUrl: ORIGIN }))
  await page.route(`${ORIGIN}/**`, async (route) => {
    const request = route.request()
    const method = request.method()
    const path = new URL(request.url()).pathname.replace(/^\/api\/v1/, '')
    const body: Json = method === 'GET' ? null : (request.postDataJSON() as Json)
    if (method !== 'GET') mounted.sent.push({ method, path, body })
    const server = `/servers/${SERVER_ID}`
    const rest = path.startsWith(server) ? path.slice(server.length) : null
    const key = `${method} ${rest ?? path}`

    const whole = `${method} ${path}`
    if (world.extra && whole in world.extra) return answer(route, world.extra[whole] as Json)
    if (key === 'GET /me') return answer(route, world.me)
    if (rest === null) {
      mounted.unknown.push(key)
      return json(route, { error: { class: 'not_found', message: 'no such address' } }, 599)
    }
    if (world.server === 'never') return // the API is silent: the page loads
    if (refusal(world.server)) return answer(route, world.server)
    const now = ended ? { ...world, ...world.after } : world

    const table: Record<string, Json | Refusal | undefined> = {
      'GET ': now.server,
      'GET /runs': now.runs,
      'GET /commands': world.commands,
      'GET /key-wait': world.keyWait,
      'GET /verbs': world.verbs,
      'GET /releases': world.releases,
      'GET /copies': world.copies,
      'GET /passport': world.passport,
      'GET /declared': world.declared,
      'GET /tags': world.tags,
      'GET /passport/changes': now.changes,
      'POST /passport/apply': world.apply,
      'GET /auto-update': world.auto,
      'GET /backups': world.backups,
      'GET /connect': world.connect,
    }
    if (key in table) return answer(route, table[key] as Json)
    if (key === 'GET /ai') {
      return route.fulfill({ status: 200, contentType: 'text/plain', body: 'the server, as text' })
    }
    if (key === 'POST /declared') {
      const ref = String((body as { ref?: unknown } | null)?.ref ?? '')
      const found = world.declaredOf[ref]
      // a ref the fixture names no version for: the installed one's
      return answer(route, found ?? world.declared)
    }
    if (key === 'PUT /passport/field') {
      const base = (world.passport as { version?: number } | null)?.version ?? 0
      return json(route, { version: base + 1 })
    }
    const run = /^GET \/runs\/(.+)$/.exec(key)?.[1]
    if (run !== undefined && world.run[decodeURIComponent(run)] !== undefined) {
      if (world.after) ended = true
      return answer(route, world.run[decodeURIComponent(run)])
    }
    // a run of the history the fixture wrote no page for: its row, as a page
    const row = (now.runs as { run_id: string; running: boolean }[]).find(
      (r) => r.run_id === decodeURIComponent(run ?? ''),
    )
    if (row !== undefined) {
      const { running, ...rest } = row as Record<string, Json> & { running: boolean }
      return json(route, { ...rest, status: running ? 'running' : 'finished' })
    }
    const command = /^GET \/commands\/(.+)$/.exec(key)?.[1]
    if (command !== undefined && world.command[command] !== undefined) {
      return answer(route, world.command[command])
    }
    mounted.unknown.push(key)
    return json(route, { error: { class: 'not_found', message: 'no such address' } }, 599)
  })
  return mounted
}
