import { createApp, type App as VueApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import '../src/assets/fonts/inter-marks.css'
import '../src/theme.css'
import '../src/panel.css'
import App from '../src/App.vue'
import { API_CLIENT, createApiClient } from '../src/api/client'
import { RUNTIME_CONFIG } from '../src/config-key'
import { createPanelI18n } from '../src/i18n'
import { createPanelRouter, guard } from '../src/router'
import { STREAM } from '../src/run'
import { useMeStore } from '../src/stores/me'
import { NOW, ORIGIN, SERVER_ID, reply, type Told, type World } from '../visual/answers'
import { HOME, PAGE_SCREENS, SERVER_SCREENS } from '../visual/screens'

// The page of the review: the Panel as it is shipped -- the same pages,
// styles and texts -- put together as src/main.ts puts it, but with nothing
// outside the page: its API is answered from the fixtures of the probe of
// the look (../visual), the address is kept in memory, the clock stands at
// the probe's moment. A bar above it chooses the screen; a screen is one of
// the probe's, so what is looked at here is what the probe compares.

interface Shown {
  name: string
  group: string
  world: () => World
  path: string
  // the `data-test` of what is pressed once the page stands
  press?: string
  // DM-235: then a row of the window chosen
  choose?: string
}

const GROUPS: [string, string][] = [
  ['mock-', 'Сервер — как в макете'],
  ['state-', 'Сервер — состояния'],
  ['empty-', 'Сервер — пустой набор'],
  ['big-', 'Сервер — большой набор'],
  ['test-branch-', 'Сервер — test на ветке'],
  ['page-', 'Остальные страницы'],
]
const groupOf = (name: string): string =>
  GROUPS.find(([prefix]) => name.startsWith(prefix))?.[1] ?? 'Прочее'

const SCREENS: Shown[] = [
  ...SERVER_SCREENS.map((s) => ({
    name: s.name,
    group: groupOf(s.name),
    world: s.world,
    path: s.tab ? `${HOME}?tab=${s.tab}` : HOME,
    press: s.press,
    choose: s.choose,
  })),
  ...PAGE_SCREENS.map((s) => ({
    name: s.name,
    group: groupOf(s.name),
    world: s.world,
    path: s.path,
  })),
]

// --- the clock stands at the probe's moment ---------------------------------
const MOMENT = Date.parse(NOW)
const RealDate = Date
class StoodDate extends RealDate {
  constructor(...given: unknown[]) {
    if (given.length === 0) super(MOMENT)
    else super(...(given as ConstructorParameters<typeof Date>))
  }
  static override now(): number {
    return MOMENT
  }
}
globalThis.Date = StoodDate as DateConstructor

// --- the API and the streams, out of the fixture ------------------------------
let world: World = SCREENS[0]!.world()
let told: Told = { unknown: [], ended: false }

const answered: typeof fetch = (input, init) => {
  const path = new URL(String(input)).pathname.replace(/^\/api\/v1/, '')
  const method = init?.method ?? 'GET'
  const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : null
  const got = reply(world, told, method, path, body)
  // the API is silent: the page goes on loading
  if (got === 'silent') return new Promise<Response>(() => undefined)
  const response =
    got.text !== undefined
      ? new Response(got.text, { status: got.status, headers: { 'Content-Type': 'text/plain' } })
      : new Response(JSON.stringify(got.json), {
          status: got.status,
          headers: { 'Content-Type': 'application/json' },
        })
  return Promise.resolve(response)
}

type Listener = (event: { data: string }) => void
class SaidSource {
  private listeners = new Map<string, Listener[]>()
  constructor(url: string) {
    const run = decodeURIComponent(url.split('/runs/')[1] ?? '')
    const said = world.stream[run]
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

// The warnings this browser "has seen": the fixture's, and no others
function seen(lines: World['seen']): void {
  try {
    const prefix = `panel.warnings.${SERVER_ID}.`
    for (let i = localStorage.length - 1; i >= 0; i -= 1) {
      const key = localStorage.key(i)
      if (key?.startsWith(prefix)) localStorage.removeItem(key)
    }
    for (const [stack, said] of Object.entries(lines ?? {})) {
      localStorage.setItem(prefix + stack, JSON.stringify(said))
    }
  } catch {
    // no storage here: the window of new warnings opens where it would not
  }
}

// --- one screen ---------------------------------------------------------------
const i18n = createPanelI18n()
document.documentElement.lang = i18n.global.locale.value
let mounted: VueApp | null = null
let turn = 0

async function pressed(id: string, mine: number): Promise<void> {
  for (let tries = 0; tries < 80 && mine === turn; tries += 1) {
    const found = document.querySelector<HTMLElement>(`#app [data-test="${id}"]`)
    if (found) return found.click()
    await new Promise((done) => setTimeout(done, 50))
  }
}

async function show(screen: Shown): Promise<void> {
  turn += 1
  const mine = turn
  mounted?.unmount()
  world = screen.world()
  told = { unknown: [], ended: false }
  seen(world.seen)

  const pinia = createPinia()
  const router = createPanelRouter(createMemoryHistory())
  const app = createApp(App, { error: null })
  app.use(pinia).use(i18n)
  const me = useMeStore(pinia)
  const api = createApiClient({
    origin: ORIGIN,
    fetchFn: answered,
    onUnauthorized: () => {
      me.clear()
      void router.replace({ name: 'login' })
    },
  })
  router.beforeEach(
    guard(
      () => me.load(api),
      () => me.me?.is_superadmin === true,
    ),
  )
  const stream = (url: string) => new SaidSource(url) as unknown as EventSource
  app
    .provide(API_CLIENT, api)
    .provide(RUNTIME_CONFIG, { apiOrigin: ORIGIN })
    .provide(STREAM, stream)
    .use(router)
  void router.push(screen.path)
  await router.isReady()
  if (mine !== turn) return
  app.mount('#app')
  mounted = app
  window.scrollTo(0, 0)
  if (screen.press) await pressed(screen.press, mine)
  if (screen.choose) await pressed(screen.choose, mine)
}

// --- the bar --------------------------------------------------------------------
const select = document.querySelector<HTMLSelectElement>('#review-screen')!
for (const [, group] of GROUPS) {
  const part = document.createElement('optgroup')
  part.label = group
  for (const screen of SCREENS.filter((s) => s.group === group)) {
    const option = document.createElement('option')
    option.value = screen.name
    option.textContent = screen.name
    part.append(option)
  }
  select.append(part)
}

const named = (name: string): Shown | undefined => SCREENS.find((s) => s.name === name)
const fromAddress = (): Shown => named(location.hash.slice(1)) ?? SCREENS[0]!

function go(screen: Shown): void {
  select.value = screen.name
  // the screen's name in the address: a link to it opens it
  if (location.hash.slice(1) !== screen.name) {
    try {
      history.replaceState(null, '', `#${screen.name}`)
    } catch {
      // the frame keeps its address: the screen is shown all the same
    }
  }
  void show(screen)
}

function step(by: number): void {
  const at = SCREENS.findIndex((s) => s.name === select.value)
  go(SCREENS[(at + by + SCREENS.length) % SCREENS.length]!)
}

select.addEventListener('change', () => go(named(select.value) ?? SCREENS[0]!))
document.querySelector('#review-prev')!.addEventListener('click', () => step(-1))
document.querySelector('#review-next')!.addEventListener('click', () => step(1))
document
  .querySelector('#review-again')!
  .addEventListener('click', () => go(named(select.value) ?? SCREENS[0]!))
window.addEventListener('hashchange', () => {
  const screen = fromAddress()
  if (screen.name !== select.value) go(screen)
})

go(fromAddress())
