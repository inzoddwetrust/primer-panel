import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { SERVER_ID, mount, type World, SPOKEN, shotName, spills } from './api'
import { COMMAND_ID, PROJECT_ID, RUN_BAD, RUN_OK, pages } from './fixtures/pages'

// The probe of the look of the Panel's other pages (FIX DM-344): the fleet,
// the projects, a project, the people, the admins, the person, the sign-in,
// a server being added, a run and a command -- in the same language as the
// server's page. There is no mock-up of them: each is compared with its
// approved picture. With SHOTS=<directory> the pictures are written there.

const SHOTS = process.env['SHOTS']

interface Screen {
  name: string
  world: () => World
  path: string
  ready: string
}

const SCREENS: Screen[] = [
  { name: 'page-fleet', world: pages.plain, path: '/', ready: '[data-test^="server-"]' },
  {
    name: 'page-projects',
    world: pages.plain,
    path: '/projects',
    ready: 'main a[href*="/projects/"]',
  },
  { name: 'page-project', world: pages.plain, path: `/projects/${PROJECT_ID}`, ready: 'main h1' },
  { name: 'page-people', world: pages.plain, path: '/people', ready: 'main h1' },
  { name: 'page-admins', world: pages.plain, path: '/superadmin/admins', ready: 'main h1' },
  { name: 'page-me', world: pages.plain, path: '/me', ready: 'main' },
  { name: 'page-login', world: pages.guest, path: '/login', ready: '[data-test="login-heading"]' },
  { name: 'page-add-server', world: pages.plain, path: '/servers/new', ready: 'main' },
  {
    name: 'page-add-server-project',
    world: pages.plain,
    path: `/projects/${PROJECT_ID}/servers/new`,
    ready: 'main',
  },
  {
    name: 'page-run-done',
    world: pages.runOk,
    path: `/servers/${SERVER_ID}/runs/${RUN_OK}`,
    ready: '[data-test="summary"]',
  },
  {
    name: 'page-run-failed',
    world: pages.runBad,
    path: `/servers/${SERVER_ID}/runs/${RUN_BAD}`,
    ready: '[data-test="summary"]',
  },
  {
    name: 'page-command',
    world: pages.command,
    path: `/servers/${SERVER_ID}/commands/${COMMAND_ID}`,
    ready: '[data-test="command-state"]',
  },
]

for (const screen of SCREENS) {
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
