import { expect, test, type Page } from '@playwright/test'
import { mount } from './api'
import { PROJECT_ID, RUN_KEY, pages } from './fixtures/pages'
import { SERVER_ID } from './answers'

// DM-235, delivery 2 (the owner's word on the pictures, 26.12): the round
// marks are round -- a person's on the project's page and the person's own,
// the point of the key's note, the person's mark in the bar -- at every
// width the probes are run at; on a phone the menu is one line under the
// bar: wider than the window, its last word is cut by the window's edge and
// the open section is in sight.

async function open(page: Page, path: string, ready: string, world = pages.plain): Promise<void> {
  const mounted = await mount(page, world())
  await page.goto(path)
  await page.locator(ready).first().waitFor()
  await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => undefined)
  await page.evaluate(() => document.fonts.ready)
  expect(mounted.unknown).toEqual([])
}

async function marks(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    [...document.querySelectorAll('.av, .hint-note .st, .top .me')].map((el) => {
      const box = el.getBoundingClientRect()
      return `${el.className} ${Math.round(box.width)}x${Math.round(box.height)}`
    }),
  )
}

test('test_probe_DM_235_the_marks_are_round', async ({ page }) => {
  for (const [path, ready, mark, world] of [
    [`/projects/${PROJECT_ID}`, 'main h1', '.av', pages.plain],
    ['/me', 'main', '.av.big', pages.plain],
    [
      `/servers/${SERVER_ID}/runs/${RUN_KEY}`,
      '[data-test="key-check"]',
      '.hint-note .st',
      pages.runKey,
    ],
  ] as const) {
    await open(page, path, ready, world)
    const found = await marks(page)
    expect(await page.locator(mark).count(), path).toBeGreaterThan(0)
    for (const m of found) {
      const [w, h] = m.split(' ').at(-1)!.split('x')
      expect(w, `${path}: ${m}`).toBe(h)
    }
  }
})

interface Line {
  words: { text: string; left: number; right: number; top: number; on: boolean }[]
  wide: number
  scrolls: boolean
}

async function menu(page: Page): Promise<Line> {
  return page.evaluate(() => {
    const nav = document.querySelector('.top .nav') as HTMLElement
    return {
      words: [...nav.querySelectorAll('a')].map((a) => {
        const box = a.getBoundingClientRect()
        return {
          text: (a.textContent ?? '').trim(),
          left: box.left,
          right: box.right,
          top: Math.round(box.top),
          on: a.classList.contains('on'),
        }
      }),
      wide: document.documentElement.clientWidth,
      scrolls: nav.scrollWidth > nav.clientWidth,
    }
  })
}

test('test_probe_DM_235_the_menu_is_one_line_on_a_phone', async ({ page }) => {
  // the phone's widths: one line, every word whole, the person's mark round
  for (const width of [320, 360]) {
    await page.setViewportSize({ width, height: 800 })
    await open(page, '/superadmin/admins', 'main h1')
    const line = await menu(page)
    expect(new Set(line.words.map((w) => w.top)).size, `${width}`).toBe(1)
    expect(line.words).toHaveLength(4)
    expect(line.scrolls, `${width}`).toBe(false)
    for (const word of line.words) expect(word.right, word.text).toBeLessThanOrEqual(line.wide)
  }
  // narrower than the menu: still one line -- the last word cut by the
  // window's edge, the open section (the last) scrolled into sight
  await page.setViewportSize({ width: 240, height: 800 })
  await open(page, '/', '[data-test^="server-"]')
  const first = await menu(page)
  expect(new Set(first.words.map((w) => w.top)).size).toBe(1)
  expect(first.scrolls).toBe(true)
  const last = first.words.at(-1)!
  expect(last.left).toBeLessThan(first.wide)
  expect(last.right).toBeGreaterThan(first.wide)
  await open(page, '/superadmin/admins', 'main h1')
  const shown = await menu(page)
  const on = shown.words.find((w) => w.on)!
  expect(on.left, JSON.stringify(shown)).toBeGreaterThanOrEqual(0)
  // a part of a pixel past the edge: the scroll is in whole pixels
  expect(on.right, JSON.stringify(shown)).toBeLessThanOrEqual(shown.wide + 1)
  for (const [w, h] of (await marks(page)).map((m) => m.split(' ').at(-1)!.split('x'))) {
    expect(w).toBe(h)
  }
})

// DM-235, delivery 2a, item 5: the switches of MCP on the page of the admins
// hold their 36 px -- the rule of the checkboxes made them circles of 20
test('test_probe_DM_235_the_switches_hold_their_width', async ({ page }) => {
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await open(page, '/superadmin/admins', 'main h1')
    const sizes = await page.evaluate(() =>
      [...document.querySelectorAll('input.sw')].map((el) => {
        const box = el.getBoundingClientRect()
        return `${Math.round(box.width)}x${Math.round(box.height)}`
      }),
    )
    expect(sizes.length, `${width}`).toBeGreaterThan(0)
    for (const size of sizes) expect(size, `${width}`).toBe('36x20')
  }
})
