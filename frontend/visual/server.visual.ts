import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { COMPARED, mount, shotName, spills } from './api'
import { HOME, SERVER_SCREENS } from './screens'

// The probe of the look of the server's page and of the update's windows
// (FIX DM-344): every screen of the set shaped as the mock-up, and the page
// of three more sets -- empty, big, a test server on a branch -- each
// compared with its approved picture; over the tolerance it is red. With
// SHOTS=<directory> nothing is compared: the pictures are written there, to
// be looked at beside the mock-up.

const SHOTS = process.env['SHOTS']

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
  if (!COMPARED) return
  if ('goto' in target) await expect(target).toHaveScreenshot(`${name}.png`, { fullPage: whole })
  else await expect(target).toHaveScreenshot(`${name}.png`)
}

for (const screen of SERVER_SCREENS) {
  test(screen.name, async ({ page }) => {
    const world = screen.world()
    const mounted = await mount(page, world)
    await page.goto(screen.tab ? `${HOME}?tab=${screen.tab}` : HOME)
    const first =
      screen.ready && !screen.press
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
    if (screen.press) {
      await page.locator(`[data-test="${screen.press}"]`).first().click()
      if (screen.choose) await page.locator(`[data-test="${screen.choose}"]`).first().click()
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
