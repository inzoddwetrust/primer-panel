import { defineConfig } from '@playwright/test'

// The probe of the look (FIX DM-344): the Panel's page built and served as it
// is shipped, its API answered from fixtures (visual/api.ts), each screen
// compared with its approved picture (visual/approved). One browser, one
// size, one clock, one time zone: a picture differs only when the page does.
const PORT = 4173

export default defineConfig({
  testDir: 'visual',
  testMatch: '**/*.visual.ts',
  snapshotPathTemplate: 'visual/approved/{arg}{ext}',
  outputDir: 'visual/.results',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI
    ? [['list'], ['html', { open: 'never', outputFolder: 'visual/.report' }]]
    : 'list',
  expect: {
    toHaveScreenshot: {
      animations: 'disabled',
      caret: 'hide',
      maxDiffPixelRatio: 0.01,
      // a shade off is a difference too: the default lets a near colour pass
      threshold: 0.02,
    },
  },
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: 'chromium',
    // text drawn the same on any machine: no hinting, no sub-pixel colour
    // and no sub-pixel placing taken from the system's settings
    launchOptions: {
      args: [
        '--font-render-hinting=none',
        '--disable-lcd-text',
        '--disable-font-subpixel-positioning',
      ],
    },
    // PANEL_WIDTH: the same screens in a narrower or a wider window
    viewport: { width: Number(process.env['PANEL_WIDTH'] ?? 1440), height: 900 },
    deviceScaleFactor: 1,
    timezoneId: 'UTC',
    locale: 'en-US',
    colorScheme: 'dark',
    trace: 'off',
    video: 'off',
  },
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}/`,
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
})
