import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { SERVER_ID, SPOKEN, mount, shotName, spills, type World } from './api'
import { big } from './fixtures/big'
import { empty } from './fixtures/empty'
import { mock } from './fixtures/mock'
import { testBranch } from './fixtures/test-branch'

// The probe of the look of the server's page and of the update's windows
// (FIX DM-344): every screen of the set shaped as the mock-up, and the page
// of three more sets -- empty, big, a test server on a branch -- each
// compared with its approved picture; over the tolerance it is red. With
// SHOTS=<directory> nothing is compared: the pictures are written there, to
// be looked at beside the mock-up.

const SHOTS = process.env['SHOTS']
const HOME = `/servers/${SERVER_ID}`

interface Screen {
  name: string
  world: () => World
  tab?: 'passport'
  // what is pressed before the picture
  act?: (page: Page) => Promise<void>
  // the part of the page pictured too, beside the whole page
  part?: string
  // what must be on the page before the picture
  ready?: string
}

const press = (id: string) => async (page: Page) => {
  await page.locator(`[data-test="${id}"]`).first().click()
}

const SCREENS: Screen[] = [
  { name: 'mock-overview', world: mock.plain },
  { name: 'mock-passport', world: mock.plain, tab: 'passport', ready: '[data-test^="block-"]' },
  { name: 'mock-u1-newer', world: mock.newer },
  {
    name: 'mock-u2-choose',
    world: mock.choose,
    act: press('button-update-orbit'),
    part: '[role=dialog]',
    ready: '[data-test^="update-back-"]',
  },
  {
    name: 'mock-u3-going',
    world: mock.going,
    act: press('product-watch'),
    part: '[role=dialog]',
    ready: '[data-test="update-steps"]',
  },
  {
    name: 'mock-u4-going',
    world: mock.going,
    ready: '[data-test="product-going"]',
    part: '[data-test="product-card"]',
  },
  {
    name: 'mock-u4-done',
    world: mock.done,
    ready: '[data-test="product-done"]',
    part: '[data-test="product-card"]',
  },
  {
    name: 'mock-u4-stopped',
    world: mock.stopped,
    ready: '[data-test="product-stopped"]',
    part: '[data-test="product-card"]',
  },
  {
    name: 'mock-u5-part',
    world: mock.newer,
    act: press('button-update-ledger'),
    part: '[role=dialog]',
    ready: '[data-test="update-part-only"]',
  },
  { name: 'mock-apply-strip', world: mock.pending, ready: '[data-test="apply-bar"]' },
  {
    name: 'mock-apply-window',
    world: mock.pending,
    act: press('apply-open'),
    part: '[role=dialog]',
    ready: '[data-test="apply-window"]',
  },
  { name: 'mock-apply-running', world: mock.applying, ready: '[data-test="apply-running"]' },
  {
    name: 'mock-new-warnings',
    world: mock.warned,
    part: '[role=dialog]',
    ready: '[data-test="warnings-window"]',
  },
  { name: 'mock-prod', world: mock.prod },
  { name: 'state-loading', world: mock.loading, ready: '[data-test="loading"]' },
  { name: 'state-not-found', world: mock.missing, ready: '[data-test="not-found"]' },
  { name: 'state-error', world: mock.failing, ready: '[role=alert], .note' },
  { name: 'state-not-connected', world: mock.waiting, ready: '[data-test="server-name"]' },
  { name: 'empty-overview', world: empty },
  { name: 'empty-passport', world: empty, tab: 'passport', ready: '[data-test^="block-"]' },
  { name: 'big-overview', world: big },
  { name: 'big-passport', world: big, tab: 'passport', ready: '[data-test^="block-"]' },
  { name: 'test-branch-overview', world: testBranch },
  {
    name: 'test-branch-passport',
    world: testBranch,
    tab: 'passport',
    ready: '[data-test^="block-"]',
  },
  {
    name: 'test-branch-u2-update',
    world: testBranch,
    act: press('button-update-orbit'),
    part: '[role=dialog]',
    ready: '[data-test="update-window"]',
  },
  {
    name: 'test-branch-u5-part',
    world: testBranch,
    act: press('button-update-ledger'),
    part: '[role=dialog]',
    ready: '[data-test="update-part-only"]',
  },
]

async function picture(target: Page | Locator, name: string, whole: boolean): Promise<void> {
  if (SHOTS) {
    mkdirSync(SHOTS, { recursive: true })
    const path = join(SHOTS, `${shotName(name)}.png`)
    if ('goto' in target) await target.screenshot({ path, fullPage: whole, animations: 'disabled' })
    else await target.screenshot({ path, animations: 'disabled' })
    return
  }
  // the approved pictures are English: another language is held to "nothing
  // spills" alone
  if (SPOKEN !== 'en') return
  if ('goto' in target) await expect(target).toHaveScreenshot(`${name}.png`, { fullPage: whole })
  else await expect(target).toHaveScreenshot(`${name}.png`)
}

for (const screen of SCREENS) {
  test(screen.name, async ({ page }) => {
    const world = screen.world()
    const mounted = await mount(page, world)
    await page.goto(screen.tab ? `${HOME}?tab=${screen.tab}` : HOME)
    const first =
      screen.ready && !screen.act
        ? screen.ready
        : world.server === 'never'
          ? '[data-test="loading"]'
          : null
    if (first) await page.locator(first).first().waitFor()
    else if (
      typeof world.server === 'object' &&
      world.server !== null &&
      !('status' in world.server)
    ) {
      await page.locator('[data-test="server-name"]').waitFor()
      await page.locator(screen.tab ? '[data-test="passport-tab"]' : '[data-test="tabs"]').waitFor()
    }
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => undefined)
    if (screen.act) {
      await screen.act(page)
      if (screen.ready) await page.locator(screen.ready).first().waitFor()
      await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => undefined)
    }
    await page.evaluate(() => document.fonts.ready)
    await picture(page, screen.name, true)
    if (screen.part) await picture(page.locator(screen.part).first(), `${screen.name}-crop`, false)
    expect(await spills(page), 'what spills on the page').toEqual([])
    // a request the fixture has no answer for, an error of the page: red
    expect(mounted.unknown, 'addresses asked that the fixture does not answer').toEqual([])
    const errors = mounted.errors.filter((e) => !/status of (404|500|599|409)/.test(e))
    expect(errors, 'errors of the page').toEqual([])
  })
}
