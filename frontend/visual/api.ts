import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import type { Page, Route } from '@playwright/test'
import { NOW, ORIGIN, SERVER_ID, reply, type Json, type Told, type World } from './answers'

// The Panel's API, answered from a fixture (FIX DM-344): every address the
// server's page asks has its answer in the `World`; an address no answer is
// written for is kept in `unknown` -- the probe fails on it, so a request the
// page starts to make is seen at once. A run's stream is a stand-in
// EventSource that says the lines and the status the fixture holds.

export { NOW, ORIGIN, SERVER_ID, refusal } from './answers'
export type { Json, Refusal, World } from './answers'

const json = (route: Route, body: Json, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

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
// The width of the window: the approved pictures are 1440 wide; at another
// width (PANEL_WIDTH) the same screens are held to "nothing spills" alone --
// the page stretches and narrows with the window.
export const WIDTH = Number(process.env['PANEL_WIDTH'] ?? 1440)
export const COMPARED = SPOKEN === 'en' && WIDTH === 1440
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
  const told: Told = { unknown: mounted.unknown, ended: false }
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
    const got = reply(world, told, method, path, body)
    if (got === 'silent') return // the API is silent: the page loads
    if (got.text !== undefined) {
      return route.fulfill({ status: got.status, contentType: 'text/plain', body: got.text })
    }
    return json(route, got.json, got.status)
  })
  return mounted
}
