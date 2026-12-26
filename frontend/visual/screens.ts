import { SERVER_ID, type World } from './answers'
import { big } from './fixtures/big'
import { empty } from './fixtures/empty'
import { mock } from './fixtures/mock'
import { COMMAND_ID, PROJECT_ID, RUN_BAD, RUN_KEY, RUN_OK, pages } from './fixtures/pages'
import { testBranch } from './fixtures/test-branch'

// The screens of the Panel that are looked at: by the probe of the look
// (./server.visual.ts, ./pages.visual.ts) and on the page of the review
// (../review) -- one list, so the review shows what the probe compares.

export const HOME = `/servers/${SERVER_ID}`

export interface ServerScreen {
  name: string
  world: () => World
  tab?: 'passport'
  // the `data-test` of what is pressed before the picture
  press?: string
  // DM-235: a row of the window chosen after the press (its `data-test`) --
  // a server on a branch opens the window on its branch
  choose?: string
  // the part of the page pictured too, beside the whole page
  part?: string
  // what must be on the page before the picture
  ready?: string
}

export interface PageScreen {
  name: string
  world: () => World
  path: string
  ready: string
}

export const SERVER_SCREENS: ServerScreen[] = [
  { name: 'mock-overview', world: mock.plain },
  { name: 'mock-passport', world: mock.plain, tab: 'passport', ready: '[data-test^="block-"]' },
  { name: 'mock-u1-newer', world: mock.newer },
  {
    name: 'mock-u2-choose',
    world: mock.choose,
    press: 'button-update-orbit',
    choose: 'version-newest',
    part: '[role=dialog]',
    ready: '[data-test^="update-back-"]',
  },
  {
    name: 'mock-u3-going',
    world: mock.going,
    press: 'product-watch',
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
    press: 'button-update-ledger',
    part: '[role=dialog]',
    ready: '[data-test="update-part-only"]',
  },
  { name: 'mock-apply-strip', world: mock.pending, ready: '[data-test="apply-bar"]' },
  {
    name: 'mock-apply-window',
    world: mock.pending,
    press: 'apply-open',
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
    press: 'button-update-orbit',
    part: '[role=dialog]',
    ready: '[data-test="update-window"]',
  },
  {
    name: 'test-branch-u5-part',
    world: testBranch,
    press: 'button-update-ledger',
    part: '[role=dialog]',
    ready: '[data-test="update-part-only"]',
  },
]

export const PAGE_SCREENS: PageScreen[] = [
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
    // DM-377: the installation waits for its key
    name: 'page-run-key',
    world: pages.runKey,
    path: `/servers/${SERVER_ID}/runs/${RUN_KEY}`,
    ready: '[data-test="key-check"]',
  },
  {
    name: 'page-command',
    world: pages.command,
    path: `/servers/${SERVER_ID}/commands/${COMMAND_ID}`,
    ready: '[data-test="command-state"]',
  },
]
