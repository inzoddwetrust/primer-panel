import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { SPOKEN, mount, shotName, spills } from './api'
import { PAGE_SCREENS } from './screens'

// The probe of the look of the Panel's other pages (FIX DM-344): the fleet,
// the projects, a project, the people, the admins, the person, the sign-in,
// a server being added, a run and a command -- in the same language as the
// server's page. There is no mock-up of them: each is compared with its
// approved picture. With SHOTS=<directory> the pictures are written there.

const SHOTS = process.env['SHOTS']

for (const screen of PAGE_SCREENS) {
  test(screen.name, async ({ page }) => {
    const mounted = await mount(page, screen.world())
    await page.goto(screen.path)
    await page.locator(screen.ready).first().waitFor()
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => undefined)
    await page.evaluate(() => document.fonts.ready)
    if (SHOTS) {
      mkdirSync(SHOTS, { recursive: true })
      await page.screenshot({
        path: join(SHOTS, `${shotName(screen.name)}.png`),
        fullPage: true,
        animations: 'disabled',
      })
    } else if (SPOKEN === 'en') {
      // the approved pictures are English; another language is held to
      // "nothing spills" alone
      await expect(page).toHaveScreenshot(`${screen.name}.png`, { fullPage: true })
    }
    expect(await spills(page), 'what spills on the page').toEqual([])
    expect(mounted.unknown, 'addresses asked that the fixture does not answer').toEqual([])
    const errors = mounted.errors.filter((e) => !/status of (401|404|500|599|409)/.test(e))
    expect(errors, 'errors of the page').toEqual([])
  })
}
