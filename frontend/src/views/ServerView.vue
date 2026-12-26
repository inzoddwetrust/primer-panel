<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, inject, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  containerOf,
  commandActs,
  entryActs,
  testAct,
  serverBoard,
  commitOf,
  shortRelease,
  type Act,
  type Change,
  type Copy,
  type Known,
  type Profile,
  type Releases,
  type Text,
} from '../actions'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ActionDialog from '../components/ActionDialog.vue'
import ApplyWindow from '../components/ApplyWindow.vue'
import PassportTab from '../components/PassportTab.vue'
import PassportWindows from '../components/PassportWindows.vue'
import ProductCard from '../components/ProductCard.vue'
import StackWarnings from '../components/StackWarnings.vue'
import UpdateWindow from '../components/UpdateWindow.vue'
import CopyValue from '../components/CopyValue.vue'
import AutoUpdateBox from '../components/AutoUpdateBox.vue'
import CopyForAi from '../components/CopyForAi.vue'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConnectBox from '../components/ConnectBox.vue'
import InsideBox from '../components/InsideBox.vue'
import InstallState from '../components/InstallState.vue'
import BackupsBox from '../components/BackupsBox.vue'
import LogSearch from '../components/LogSearch.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import { lookAtKey, refusedWords } from '../keyLook'
import LiveButton from '../components/LiveButton.vue'
import RemoveServer from '../components/RemoveServer.vue'
import ReinstallServer from '../components/ReinstallServer.vue'
import type { Connection } from '../connect'
import { attentionOf, viaMark, warnedOf, type FleetServer } from '../fleet'
import { rememberLines, rememberedLines, warningsKey } from '../remembered'
import ModalWindow from '../components/ModalWindow.vue'
import {
  PASSPORT,
  brandAct,
  heldAt,
  productAct,
  productOf,
  releaseOf,
  sameValue,
  serviceAt,
  servicesOf,
  stacksOf,
  type ServiceComponent,
} from '../components'
import { mayEdit, shown, type Declared, type Passport, type ProductVerb } from '../passport'
import { stackCards } from '../cards'
import { PASSPORT_EDIT, createPassportEdit } from '../passportEdit'
import { unanswered } from '../restart'
import { STREAM, type KeyWait, type Line, type RunPage, type StreamSource } from '../run'
import { useRuntimeConfig } from '../config-key'
import {
  outOf,
  comparedOf,
  partChoices,
  productChoices,
  type Dates,
  resultOf,
  runningOf,
  progressOf,
  stepNow,
  stepsOf,
  type Choice,
  type Going,
  type Result,
} from '../updates'
import type { Button, RunRow } from '../server'
import { useMeStore } from '../stores/me'
import { ago, between, date, dayAndTime, length } from '../when'
import { codeText } from '../codes'
import { PACKAGES, historyTitle } from '../history'
import { outcomeOf, type Outcome } from '../outcome'
import { gigabytes, ringOf, sizeOf, stepWord, verbWord } from '../words'

// A server's card (DM-155). Changed by DM-221: the canvas' board "Сервер".
// Changed by DM-229: the boards "Сервер — тестовый / боевой: новые действия"
// -- the actions are tasks, not the machine's verbs: by the server's role,
// what stands on it and the person's rights (src/actions.ts); under each
// button a phrase of what it does; each opens a window (ActionDialog) and,
// queued, leads to the command's screen ("waits for the server"). Start,
// stop, restart -- at each stack's entry and container, by its state. No
// "More", no form. Read again every REFRESH_MS while the page is open.
// Changed by FIX DM-344: the page is the approved mock-up word for word in
// its look, and every name on it is the server's -- its stacks, its slots,
// its keys, its commands; "Apply on the server" opens only by the button of
// the strip "N changes not applied", and while an apply or an update is
// queued or going (by the Panel's database, not this page's memory) the
// strip shows how far it is and has no Apply.

const props = defineProps<{ serverId: string }>()
const REFRESH_MS = 30_000
// how many of the last runs are read for a fact the card needs (the last
// check, the last list of samples)
const LOOK_BACK = 5

const { t, te, locale } = useI18n()
const { me } = storeToRefs(useMeStore())
const api = useApi()
const router = useRouter()
const route = useRoute()
// DM-344 (Р1): the tab of the page -- Overview, or the server's passport
// (`?tab=passport`; the old address of the passport leads here)
const tab = computed(() => (route.query['tab'] === 'passport' ? 'passport' : 'overview'))

interface CommandRow {
  id: string
  verb: string
  state: string
  requested_by: string
  // DM-249: a button of the Panel, or an AI assistant for the person
  via: 'panel' | 'mcp'
  requested_at: string
  run_id: string | null
}
interface Findings {
  steps: { name: string; status: string; verify: Record<string, unknown> | null }[]
  doctor_diff: Record<string, unknown>[] | null
}

const head = ref<FleetServer | null>(null)
const runs = ref<RunRow[]>([])
const pending = ref<CommandRow[]>([])
const keyWait = ref<KeyWait | null>(null)
const buttons = ref<Button[]>([])
const releases = ref<Releases | null>(null)
const copies = ref<Copy[] | null>(null)
const branch = ref<string | null>(null)
// the server's addresses, as its passport names them: `domains.<name>`
const domains = ref<{ name: string; host: string; href: string | null }[]>([])
// where an address of the passport leads; null -- it reads as no host
function siteOf(host: string): string | null {
  try {
    return new URL('https://' + host).href
  } catch {
    return null
  }
}
const behind = ref<string | null>(null)
// the check that found it: its line of the history says so
const behindRun = ref<string | null>(null)
const profiles = ref<Profile[] | null>(null)
const missingServer = ref(false)
const error = ref<unknown>(null)
const open = ref<Act | null>(null)
// DM-310: what applying the passport changes, and its window open
interface Changes {
  version: number | null
  applied: number | null
  state: 'applied' | 'pending' | 'unknown' | 'absent'
  changes: Change[]
  // DM-326: the update of the server queued or going
  running?: { command_id: string | null; run_id: string | null } | null
  // DM-326: the lock reached the passport's version of these services
  reached?: Record<string, string>
}
const changes = ref<Changes | null>(null)
const applying = ref(false)
// DM-323 (Р5): the brand's "↑" applies the brand alone -- `update brand`
const brandOnly = ref(false)
// DM-326: the window of a service's "↑" -- its line, the rest counted
const serviceOnly = ref<string | null>(null)
const serviceRows = computed(() =>
  (changes.value?.changes ?? []).filter((c) => c.component === `service ${serviceOnly.value}`),
)
const otherRows = computed(() => (changes.value?.changes ?? []).length - serviceRows.value.length)
// DM-317, DM-323: the Panel's own server restarts the Panel -- the card says
// so, not an error
const restarting = ref(false)
// DM-323: the commands the installed version of the product declares
const verbs = ref<ProductVerb[] | null>(null)
const READ_AGAIN_MS = 5000
let reading: ReturnType<typeof setTimeout> | undefined
const applyError = ref<unknown>(null)
let timer: ReturnType<typeof setInterval> | undefined

const base = () => apiPath`/api/v1/servers/${props.serverId}`

function quiet(failure: unknown): void {
  // a server not seen is the head's to say
  if (!(failure instanceof ApiError && failure.status === 404)) error.value = failure
}

async function load(): Promise<void> {
  try {
    const [found, history] = await Promise.all([
      api.get<FleetServer>(base()),
      api.get<RunRow[]>(apiPath`${base()}/runs`),
    ])
    head.value = found
    runs.value = history
    restarting.value = false
  } catch (failure: unknown) {
    if (failure instanceof ApiError && failure.status === 404) {
      missingServer.value = true
      return
    }
    if (head.value !== null && unanswered(failure)) {
      restarting.value = true
      return
    }
    error.value = failure
  }
  await loadPending()
}

// The commands no run is made of yet: the first lines of the history.
async function loadPending(): Promise<void> {
  try {
    const commands = await api.get<CommandRow[]>(apiPath`${base()}/commands`)
    // changed by DM-344 (Б6): the Panel's own reading of a version is no line
    pending.value = commands
      .filter((c) => c.verb !== 'declared')
      .filter((c) => c.run_id === null && (c.state === 'queued' || c.state === 'taken'))
      .reverse()
  } catch (failure: unknown) {
    quiet(failure)
  }
}

// DM-235: "Check the key" on the card, as on the run's page -- the one press
// (`lookAtKey`); the card has no stream, so the wait is read again while the
// press waits, and the press stops once the page is left.
const keyLeft = new AbortController()
const keyCheck = computed(() =>
  keyWait.value?.can_key_look === true &&
  keyWait.value.wait_s === null &&
  keyWait.value.state === 'waiting'
    ? checkKey
    : undefined,
)
function checkKey(): Promise<boolean | string> {
  const wait = keyWait.value
  if (!wait) return Promise.resolve(false)
  return lookAtKey({
    api,
    serverId: props.serverId,
    runId: wait.run_id,
    wait: keyWait,
    refused: (command) => refusedWords(command, locale.value, t, te),
    unanswered: t('key.unanswered'),
    poll: loadKey,
    signal: keyLeft.signal,
  })
}

// The wait for a key of the server's running run (DM-159).
async function loadKey(): Promise<void> {
  try {
    keyWait.value = await api.get<KeyWait | null>(apiPath`${base()}/key-wait`)
  } catch (failure: unknown) {
    quiet(failure)
  }
}

async function loadButtons(): Promise<void> {
  try {
    buttons.value = await api.get<Button[]>(apiPath`${base()}/verbs`)
  } catch (failure: unknown) {
    quiet(failure)
  }
}

async function loadKept(): Promise<void> {
  try {
    const [found, kept] = await Promise.all([
      api.get<Releases>(apiPath`${base()}/releases`),
      api.get<Copy[]>(apiPath`${base()}/copies`),
    ])
    releases.value = found
    copies.value = kept
  } catch (failure: unknown) {
    quiet(failure)
  }
}

// What the head takes from the passport: the server's addresses
// (`domains.<name>`, by the names the passport gives them) and the branch of
// a test server (`product.ref`). Read once -- the passport is read under the
// lock of primer-ops; not readable -- the head stands without the addresses,
// the branch the last check named stands in.
async function loadBranch(): Promise<void> {
  try {
    const passport = await api.get<Passport>(apiPath`${base()}/passport`)
    if (!shown(passport)) return
    domains.value = passport.fields.flatMap((f) =>
      f.path.length === 2 && f.path[0] === 'domains' && typeof f.value === 'string' && f.value
        ? [{ name: String(f.path[1]), host: f.value, href: siteOf(f.value) }]
        : [],
    )
    if (head.value?.role === 'prod') return
    const ref = passport.fields.find((f) => f.path.join('.') === 'product.ref')?.value
    if (typeof ref === 'string') branch.value = ref
  } catch {
    // the card stands without it
  }
}

// DM-323: the commands of the version installed -- its release as the box
// measured it (the API knows it); read by the machine's `declared` on the
// person's button, or by the passport's page; asked again while being read.
const installed = ref<Declared | null>(null)

// DM-380: a server on a branch stands on a new commit after each deploy --
// its commands not read yet are asked as the card opens (the person's button,
// pressed for them once a commit), not left to the button
const askedOnce = new Set<string>()

function took(found: Declared | null): void {
  clearTimeout(reading)
  installed.value = found
  verbs.value = found?.fact?.verbs ?? null
  if (found?.state === 'reading') reading = setTimeout(() => void loadVerbs(), READ_AGAIN_MS)
  const product = head.value?.components?.product
  const onBranch = product !== undefined && 'kind' in product && product.kind === 'branch'
  if (found?.state === 'absent' && onBranch && mayVerb('verb') && !askedOnce.has(found.ref)) {
    askedOnce.add(found.ref)
    void readVerbs()
  }
}

async function loadVerbs(): Promise<void> {
  try {
    took(await api.get<Declared | null>(apiPath`${base()}/declared`))
  } catch {
    // the card stands without them
  }
}

async function readVerbs(): Promise<boolean> {
  const ref = installed.value?.ref
  if (!ref) return false
  try {
    took(await api.post<Declared>(apiPath`${base()}/declared`, { ref }))
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

// DM-312: the stacks of the server, each with its containers
// (`<entry>:<service>`), for "Where" of the search in the logs
const searchStacks = computed(() =>
  (head.value?.stacks ?? []).map((stack) => ({
    stack: stack.stack,
    containers: (stack.entries ?? []).flatMap((entry) =>
      (entry.services ?? []).map((service) => containerOf(entry.entry, service.service)),
    ),
  })),
)
// DM-325: the branch the product runs by, offered to the auto-update
const productRef = computed(() => {
  const product = head.value?.components?.product
  return product && 'ref' in product ? product.ref : null
})
// --- DM-338: a warning of a stack this browser has not seen -- a window ------
// The last set of lines of each stack is this browser's (`remembered.ts`):
// a line not in it pops up once; the window closed ("Seen"), the set is the
// lines now. Lines gone are gone from the set; a stack not known keeps its
// set. A browser that keeps nothing: the window once on this page.
const newWarnings = ref<{ stack: string; lines: string[] }[]>([])
const seenHere = new Map<string, string[]>()

function seenOf(stack: string): string[] {
  const key = warningsKey(props.serverId, stack)
  return rememberedLines(key) ?? seenHere.get(key) ?? []
}

function keepSeen(stack: string, lines: string[]): void {
  const key = warningsKey(props.serverId, stack)
  seenHere.set(key, lines)
  rememberLines(key, lines)
}

function lookWarnings(): void {
  const found = head.value
  if (!found || newWarnings.value.length > 0) return // a window open: it waits
  const fresh: { stack: string; lines: string[] }[] = []
  for (const part of found.stacks ?? []) {
    const warned = warnedOf(found, part.stack)
    if (!warned?.known) continue
    const seen = seenOf(part.stack)
    const lines = warned.lines.filter((line) => !seen.includes(line))
    if (lines.length > 0) fresh.push({ stack: part.stack, lines })
    else keepSeen(part.stack, warned.lines)
  }
  newWarnings.value = fresh
}

function seenWarnings(): void {
  const found = head.value
  for (const part of found?.stacks ?? []) {
    const warned = found ? warnedOf(found, part.stack) : null
    if (warned?.known) keepSeen(part.stack, warned.lines)
  }
  newWarnings.value = []
}
watch(head, lookWarnings)

// --- DM-328: the keys of the passport, each in the card of its component ----
const passportEdit = createPassportEdit(
  props.serverId,
  computed(() => head.value !== null && mayEdit(me.value, head.value.project.id)),
)
provide(PASSPORT_EDIT, passportEdit)
// changed by DM-344 (Р4): a card of the Overview opened reads nothing -- what
// a version declares is asked on the passport's tab and in the update window
// a key saved: what applying changes, read again
watch(passportEdit.saved, (made) => {
  if (made) void loadChanges()
})
const productStack = computed(() => {
  const product = head.value?.components?.product
  return product && 'stack' in product ? product.stack : null
})
// the stacks of the passport no component names: a card each, not installed
const installedStacks = computed(() => {
  const services = head.value?.components?.services
  // a stack once: the components name it, and so does the box's measure
  return [
    ...new Set([
      ...(productStack.value === null ? [] : [productStack.value]),
      ...(Array.isArray(services) ? services : []).map((s) => s.stack),
      ...(head.value?.stacks ?? []).map((s) => s.stack),
    ]),
  ]
})
const extraStacks = computed(() => {
  const found = passportEdit.passport.value
  if (!shown(found)) return []
  const installed = installedStacks.value
  return stackCards(
    productStack.value,
    [],
    found.fields,
    found.secrets,
    passportEdit.fact.value,
  ).filter((stack) => !installed.includes(stack))
})
// DM-344 (Р2): "N changes not applied" -- the passport's version less the
// one the server applied; not known -- the rows of what changes
const notApplied = computed(() => {
  const found = changes.value
  if (!found) return 0
  if (found.version !== null && found.applied !== null) return found.version - found.applied
  return found.changes.length
})
// the version under a block's name on the passport's tab
const cardVersions = computed((): Record<string, string> => {
  const found: Record<string, string> = {}
  const p = product.value
  if (p) found[p.stack] = runningOf(p) ?? ''
  for (const part of parts.value) found[part.stack] = releaseOf(part.release) ?? ''
  return found
})
// DM-344: the cards of the passport's tab -- the product's, each part's,
// the stacks the passport names that no component does
const cardStacks = computed(() => [...installedStacks.value, ...extraStacks.value])

// DM-323 (Б8): the tags of the product's repository now (GitHub), not the
// box's mirror -- null: not read; `live: false` -- GitHub did not answer.
// DM-235: through the Panel's GitHub app -- the dates (`dated`, `running`,
// `head`); and, the app not on the repository, who installs it (`install`)
interface Tags {
  tags: string[]
  live: boolean
  said: string | null
  dated?: Dates['tags']
  running?: string | null
  head?: Dates['head']
  install?: { repo: string; account: string; url: string } | null
}
const tags = ref<Tags | null>(null)

async function loadTags(): Promise<void> {
  try {
    tags.value = await api.get<Tags>(apiPath`${base()}/tags`)
  } catch {
    tags.value = null
  }
}

// DM-235 (R1 of the gate): the newest commit of each brand slot's branch as
// the repository has it now -- read through the Panel's GitHub app, once a
// page; a slot GitHub gave no head of stays the box's mirror's
const heads = ref<Record<string, string>>({})
async function loadHeads(): Promise<void> {
  const brand = head.value?.components?.brand ?? []
  for (const slot of brand.filter((b) => b.kind === 'branch')) {
    try {
      const found = await api.get<Tags>(apiPath`${base()}/tags?slot=${slot.slot}`)
      if (found.head) heads.value = { ...heads.value, [slot.slot]: found.head.commit }
    } catch {
      // the mirror's then
    }
  }
}

// DM-323 (Р4): "Copy for AI" -- the server in one text, made by the API
async function textForAi(): Promise<string> {
  return api.text(apiPath`${base()}/ai`)
}

// DM-310: what applying the passport changes on the server.
async function loadChanges(): Promise<void> {
  try {
    changes.value = await api.get<Changes>(apiPath`${base()}/passport/changes`)
  } catch {
    // the card stands without it: the brand's button by the mirror alone
  }
}

// DM-310 (the dispatcher's Р3): the product's version goes into the passport
// -- a field changed only when it differs -- and the window "Apply on the
// server" opens with what changes.
async function intoPassport(all: Record<string, unknown>[]): Promise<void> {
  const edits = all.filter((args) => Array.isArray(args['path']))
  if (edits.length > 0) {
    let passport = await api.get<Passport>(apiPath`${base()}/passport`)
    for (const args of edits) {
      if (!shown(passport)) throw new ApiError(409, 'conflict', t('apply.no_passport'), null)
      const path = args['path'] as string[]
      // DM-375: a whole `services.<stack>` too -- the mapping of its leaves
      if (sameValue(heldAt(passport.fields, path), args['value'])) continue
      await api.put(apiPath`${base()}/passport/field`, {
        base: passport.base,
        path,
        value: args['value'],
      })
      passport = await api.get<Passport>(apiPath`${base()}/passport`)
    }
    void passportEdit.load()
  }
  // DM-326: a service's version -- the window with its line
  const service = edits.map((args) => args['path'] as string[]).find((p) => p[0] === 'services')
  serviceOnly.value = service?.[1] ?? null
  await loadChanges()
  open.value = null
  applyError.value = null
  applying.value = true
}

// A component's button: the product's and the brand's (DM-310) -- the brand,
// nothing to choose, opens "Apply on the server" at once.
function openAct(act: Act): void {
  if (act.verb === PASSPORT && act.dialog.field === null && act.dialog.choice === null) {
    applyError.value = null
    // changed by DM-323 (Р5): the brand's button applies the brand alone
    brandOnly.value = act.id === 'update-brand'
    applying.value = true
    void loadChanges()
    return
  }
  // DM-323 (Б8): the product's tags as the repository has them now -- read
  // first, the window built of them
  if (act.verb === PASSPORT && act.dialog.choice !== null) {
    void loadTags().then(() => {
      open.value = (known.value && productAct(known.value)) ?? act
    })
    return
  }
  open.value = act
}

// DM-323 (Р5): the rows of the brand alone -- what the passport changes of it,
// or its slots whose branch has newer code in the box's mirror
const brandChanges = computed((): Change[] => {
  const asked = (changes.value?.changes ?? []).filter((c) => c.component.startsWith('brand'))
  if (asked.length > 0) return asked
  const brand = head.value?.components?.brand ?? []
  return brand
    .filter((slot) => slot.remote && !('unmeasured' in slot.remote) && slot.remote.head)
    .map((slot) => ({
      component: `brand ${slot.slot}`,
      // changed by DM-326: by the commit that stands, not `<repo>@<commit>`
      now: shortRelease(commitOf(releaseOf(slot.release) ?? '')),
      will:
        shortRelease(
          slot.remote && !('unmeasured' in slot.remote) ? (slot.remote.head?.commit ?? '') : '',
        ) ?? '',
    }))
    .filter((c) => c.now !== c.will)
})

function closeApply(): void {
  applying.value = false
  brandOnly.value = false
  serviceOnly.value = null
}

async function applyBrand(): Promise<boolean> {
  applyError.value = null
  try {
    await queue('update', [{ component: 'brand' }])
    return true
  } catch (failure: unknown) {
    applyError.value = failure
    return false
  }
}

async function findings(runId: string): Promise<Findings | null> {
  const page = await api.get<{ findings: Findings | null }>(apiPath`${base()}/runs/${runId}`)
  return page.findings
}

// What the last runs found that the card shows: the ref the last check found
// new code on, and the profiles of samples the last `seed --list` read.
async function loadFound(): Promise<void> {
  try {
    const doctor = runs.value.find((r) => r.verb === 'doctor' && r.verdict !== null)
    if (doctor) {
      const found = await findings(doctor.run_id)
      const item = found?.doctor_diff?.find((d) => d['code'] === 'fetch_root:fetch')
      behind.value = typeof item?.['ref'] === 'string' ? item['ref'] : null
      behindRun.value = behind.value === null ? null : doctor.run_id
    }
    const seeds = runs.value
      .filter((r) => r.verb === 'seed' && r.verdict?.result === 'green')
      .slice(0, LOOK_BACK)
    for (const run of seeds) {
      const found = await findings(run.run_id)
      const listed = found?.steps.find((s) => s.name === 'seed_list' && s.status === 'ok')
      if (listed?.verify) {
        profiles.value = profilesOf(listed.verify, head.value?.role ?? '')
        break
      }
    }
  } catch (failure: unknown) {
    quiet(failure)
  }
}

// The profiles a command can run: `when: command`, of this role (none named
// -- every role).
function profilesOf(fact: Record<string, unknown>, role: string): Profile[] {
  const entries = fact['entries']
  if (typeof entries !== 'object' || entries === null) return []
  const found: Profile[] = []
  for (const [entry, list] of Object.entries(entries as Record<string, unknown>)) {
    if (!Array.isArray(list)) continue
    for (const item of list as Record<string, unknown>[]) {
      const roles = item['roles']
      if (item['when'] !== 'command' || typeof item['profile'] !== 'string') continue
      if (Array.isArray(roles) && !roles.includes(role)) continue
      found.push({ entry, profile: item['profile'] })
    }
  }
  return found
}

onMounted(async () => {
  void loadButtons()
  void loadKey()
  void loadKept()
  await load()
  if (head.value && head.value.connected !== false) void passportEdit.load()
  if (mayVerb('verb')) void loadVerbs()
  if (head.value) void loadBranch()
  if (head.value) void loadHeads()
  // DM-235 (delivery 2a): the tile's "… is out" -- by the repository's dates
  if (head.value?.components?.product) void loadTags()
  // changed by FIX DM-344: the window "Apply on the server" never opens by
  // itself -- a passport saved and not applied is the strip's to say; an
  // apply or an update the database holds as queued or going is followed
  await loadChanges()
  const found = changes.value
  if (found?.running) void follow(found.running.command_id, found.running.run_id)
  void loadFound()
  timer = setInterval(() => {
    void load()
    void loadKey()
    // what the database says of an apply going: another person's too
    if (!goes.value) void loadChanges().then(followRunning)
  }, REFRESH_MS)
})
onBeforeUnmount(() => {
  keyLeft.abort()
  clearInterval(timer)
  clearTimeout(waiting)
  stream?.close()
  clearTimeout(reading)
  passportEdit.stop()
})

// When the last renewal by the timer failed: its end, or null.
const renewFailed = computed((): string | null => {
  const last = runs.value.find((r) => r.verb === 'ssl renew' && r.started_by.kind === 'timer')
  return last?.verdict?.result === 'red' ? (last.ended_at ?? last.started_at) : null
})

const known = computed((): Known | null => {
  if (!head.value) return null
  return {
    verbs: verbs.value,
    tags: tags.value,
    heads: heads.value,
    server: head.value,
    buttons: buttons.value,
    releases: releases.value,
    copies: copies.value,
    branch: branch.value ?? behind.value,
    behind: behind.value,
    profiles: profiles.value,
    renewFailed: renewFailed.value,
    changes: changes.value?.changes ?? null,
    when: (moment: string) => dayAndTime(moment, t, locale.value, new Date(), true),
    size: (bytes: number) => sizeOf(bytes, t, locale.value),
    now: new Date(),
  }
})

// --- DM-344: the update of the product and of one part (the mock-up) --------
// One window: the versions, what comes with one; pressed, the version goes
// into the passport and the passport is applied -- one command; while one is
// queued or going, Update shows it and queues nothing (Р3, Р5).
const product = computed(() => (known.value ? productOf(known.value) : null))
const productName = computed(() => product.value?.stack ?? '')
const mirrorTags = computed(() => {
  const remote = product.value?.remote
  return remote && !('unmeasured' in remote) ? remote.tags.map((tag) => tag.tag) : []
})
// changed by DM-235 (delivery 2a): the tile's "… is out" -- the repository's
// versions and dates where the Panel read them (the window's data), else
// the box's mirror; on a commit with no dates no release is called out
const liveTags = computed(() =>
  tags.value?.live === true ? (tags.value.tags ?? []) : mirrorTags.value,
)
const dates = computed((): Dates | null =>
  tags.value?.live === true && tags.value.dated
    ? {
        tags: tags.value.dated,
        running: tags.value.running ?? null,
        head: tags.value.head ?? null,
      }
    : null,
)
const newer = computed(() =>
  product.value ? outOf(product.value, liveTags.value, dates.value) : null,
)
const compared = computed(() =>
  product.value ? comparedOf(product.value, liveTags.value, dates.value) : true,
)
const parts = computed((): ServiceComponent[] => (known.value ? servicesOf(known.value) : []))
const mayUpdate = computed(() => mayVerb('update') && head.value?.connected !== false)
// the window: of the product (its stack) or of a part; null -- closed
const updating = ref<{
  kind: 'product' | 'part'
  stack: string
  choices: Choice[]
  install?: Tags['install']
} | null>(null)
const going = ref<Going | null>(null)
const starting = ref(false)
const updateError = ref<unknown>(null)
const goes = computed(() => going.value !== null && going.value.result === null)
const config = useRuntimeConfig()
// a page without streams (a test that gives none) follows by the run's page
const openStream = inject(STREAM, null)
let stream: StreamSource | null = null
let waiting: ReturnType<typeof setTimeout> | undefined
const FOLLOW_MS = 3000

async function openUpdate(kind: 'product' | 'part', stack: string): Promise<void> {
  updateError.value = null
  // an update going: the window shows it, nothing new is asked
  if (goes.value || changes.value?.running) {
    updating.value = { kind, stack, choices: [] }
    if (!going.value && changes.value?.running) {
      void follow(changes.value.running.command_id, changes.value.running.run_id)
    }
    return
  }
  if (kind === 'product' && product.value) {
    await loadTags() // the repository's tags now; the mirror's when GitHub is silent
    const onBranch = head.value?.role === 'test' ? branch.value : null
    // DM-235: the dates are the repository's, read through the Panel's app
    updating.value = {
      kind,
      stack,
      choices: productChoices(product.value, liveTags.value, onBranch, dates.value),
      install: tags.value?.install ?? null,
    }
    return
  }
  const part = parts.value.find((p) => p.stack === stack)
  if (part) updating.value = { kind, stack, choices: partChoices(part) }
}

// Fields into the passport, each only when it differs (DM-310).
async function writeFields(edits: { path: string[]; value: unknown }[]): Promise<void> {
  let passport = await api.get<Passport>(apiPath`${base()}/passport`)
  for (const edit of edits) {
    if (!shown(passport)) throw new ApiError(409, 'conflict', t('apply.no_passport'), null)
    // DM-375: a whole `services.<stack>` too -- the mapping of its leaves
    if (sameValue(heldAt(passport.fields, edit.path), edit.value)) continue
    await api.put(apiPath`${base()}/passport/field`, { base: passport.base, ...edit })
    passport = await api.get<Passport>(apiPath`${base()}/passport`)
  }
}

async function startUpdate(asked: { version: string; keep: string[] }): Promise<void> {
  const window_ = updating.value
  if (!window_ || starting.value) return // a second press: the first goes
  starting.value = true
  updateError.value = null
  const from =
    window_.kind === 'product'
      ? product.value
        ? runningOf(product.value)
        : null
      : (releaseOf(parts.value.find((p) => p.stack === window_.stack)?.release ?? '') ?? null)
  try {
    const installed = new Map(parts.value.map((p) => [p.stack, releaseOf(p.release)]))
    const edits =
      window_.kind === 'product'
        ? [
            { path: ['product', 'ref'], value: asked.version },
            ...asked.keep.map((stack) => serviceAt(stack, installed.get(stack) ?? '')),
          ]
        : [serviceAt(window_.stack, asked.version)]
    await writeFields(edits)
    void passportEdit.load()
    let made: CommandRow | null = null
    try {
      made = await api.post<CommandRow>(apiPath`${base()}/passport/apply`, { confirmed: true })
    } catch (failure: unknown) {
      // one is running already: the window follows it, nothing more is queued
      if (!(failure instanceof ApiError && failure.status === 409)) throw failure
      await loadChanges()
      if (!changes.value?.running) throw failure
    }
    const running = changes.value?.running
    going.value = {
      subject: window_.stack,
      from,
      to: asked.version,
      command: made?.id ?? running?.command_id ?? null,
      run: made ? null : (running?.run_id ?? null),
      steps: [],
      result: null,
    }
    void follow(going.value.command, going.value.run)
  } catch (failure: unknown) {
    updateError.value = failure
  } finally {
    starting.value = false
  }
}

// An apply the database holds that this page does not follow yet.
function followRunning(): void {
  const running = changes.value?.running
  if (running && !goes.value) void follow(running.command_id, running.run_id)
}

// The command, then its run: the run's lines by its stream, its steps in
// words; the run over -- its result by its verdict's steps (Р5).
async function follow(command: string | null, run: string | null): Promise<void> {
  clearTimeout(waiting)
  if (!going.value || going.value.result !== null) {
    const from = product.value ? runningOf(product.value) : null
    going.value = {
      subject: productName.value,
      from,
      // what the passport asks for is where an apply leads
      to: productRef.value && productRef.value !== from ? productRef.value : '',
      command,
      run,
      steps: [],
      result: null,
    }
  }
  if (run === null) {
    await loadChanges()
    const found = changes.value?.running
    if (found?.run_id) return listenRun(found.run_id)
    if (!found) return finishFrom(command)
    waiting = setTimeout(() => void follow(command, null), FOLLOW_MS)
    return
  }
  listenRun(run)
}

function listenRun(run: string): void {
  if (!going.value) return
  going.value = { ...going.value, run }
  stream?.close()
  let path: string
  try {
    path = String(apiPath`/api/v1/streams/servers/${props.serverId}/runs/${run}`)
  } catch {
    return
  }
  if (openStream === null) return
  const lines: Line[] = []
  let last = 0
  stream = openStream(config.apiOrigin + path)
  stream.addEventListener('line', (event) => {
    const line = JSON.parse(event.data) as Line
    if (typeof line.seq === 'number') {
      if (line.seq <= last) return
      last = line.seq
    }
    lines.push(line)
    if (going.value) going.value = { ...going.value, steps: stepsOf(lines) }
  })
  stream.addEventListener('status', (event) => {
    const next = (JSON.parse(event.data) as { status: string }).status
    if (next === 'finished' || next === 'abandoned') {
      stream?.close()
      stream = null
      void ended(run)
    }
  })
}

async function ended(run: string): Promise<void> {
  try {
    const page = await api.get<RunPage>(apiPath`${base()}/runs/${run}`)
    const result: Result = resultOf(page.verdict?.result ?? 'red', page.findings?.steps ?? [])
    if (going.value) going.value = { ...going.value, result }
  } catch {
    // the history says it
  }
  await load()
  await loadChanges()
}

// The command ended without a run the page saw: its run, or nothing more.
async function finishFrom(command: string | null): Promise<void> {
  if (command === null) return
  try {
    const found = await api.get<CommandRow>(apiPath`${base()}/commands/${command}`)
    if (found.run_id) return listenRun(found.run_id)
    if (going.value && found.state !== 'queued' && found.state !== 'taken') {
      going.value = { ...going.value, result: { look: 'stopped', code: found.state, params: {} } }
    }
  } catch {
    // the history says it
  }
}

// "Add the setting" of a stopped update: the passport's tab, at the block of
// the part the stop is of -- the key is not marked: the machine names none
function toSetting(stack: string | null): void {
  void router.push({
    name: 'server',
    params: { serverId: props.serverId },
    query: stack === null ? { tab: 'passport' } : { tab: 'passport', part: stack },
  })
}

function closeUpdate(): void {
  updating.value = null
  updateError.value = null
}

// The last update the history has, said on the card: how it ended.
const lastUpdate = computed(() => {
  const run = runs.value.find((r) => r.verb === 'update' && !r.running && r.verdict !== null)
  if (!run || !run.verdict) return null
  const result = resultOf(run.verdict.result, run.findings?.steps ?? [])
  const failed = run.findings?.steps.find((step) => step.status === 'failed')
  const code = failed?.reason?.['code']
  const params = { ...(failed?.reason ?? {}) }
  delete params['code']
  return {
    result,
    to: typeof run.args?.['ref'] === 'string' ? run.args['ref'] : null,
    reason:
      typeof code === 'string'
        ? (codeText(locale.value, code, params) ?? code)
        : result.look === 'stopped'
          ? t('update.no_reason')
          : null,
    when: run.ended_at ?? run.started_at ?? '',
    took: between(run.started_at ?? null, run.ended_at ?? null),
  }
})
// "2 minutes ago · took 14 min" of the update that is just done
const doneNote = computed(() => {
  const last = lastUpdate.value
  if (!last || last.result.look !== 'done' || !last.when) return null
  const took = length(last.took, t)
  return [ago(last.when, t), took ? t('update.took', { length: took }) : '']
    .filter(Boolean)
    .join(' · ')
})

// a part's newer version on a test server ("0.9.1 is out"), or null
function partNewer(part: ServiceComponent): string | null {
  const [first] = partChoices(part)
  return first?.note === 'newest' ? first.value : null
}
// the brand's tile: named as the passport's section of it (the owner's word
// 21.12); its slots inside it, its Update when newer code
const brandTile = computed(() => {
  const brand = known.value?.server.components?.brand ?? []
  if (brand.length === 0 || !known.value) return null
  const act = brandAct(known.value)
  return {
    // a row a slot, as the snapshot names it, with its commit (the dispatcher)
    slots: brand.map((slot) => ({
      slot: slot.slot,
      version: shortRelease(commitOf(releaseOf(slot.release) ?? '')) ?? t('fleet.no_data'),
    })),
    act: act && act.off === null && brandChanges.value.length > 0 ? act : null,
    // not known whether newer code is out: said, not "up to date"
    unknown: act?.off && act.off.key !== 'comp.brand.latest' ? say(act.off) : null,
  }
})
// the product's commands (DM-323), in one block of their own (the mock-up)
const productCommands = computed(() =>
  known.value && known.value.server.stacks?.length !== 0 ? commandActs(known.value) : [],
)
const diskLine = computed(() =>
  disk.value
    ? t('server.free_of', {
        free: gigabytes(disk.value.free_bytes, locale.value),
        total: gigabytes(disk.value.total_bytes, locale.value),
      })
    : t('fleet.no_data'),
)
const memoryLine = computed(() =>
  memory.value
    ? t('server.free_of', {
        free: gigabytes(memory.value.available_bytes, locale.value),
        total: gigabytes(memory.value.total_bytes, locale.value),
      })
    : t('fleet.no_data'),
)

// "Roll back" of the card: the act of the board (DM-229), its window.
const rollbackAct = computed(
  () => whole.value.groups.flatMap((g) => g.acts).find((act) => act.id === 'rollback') ?? null,
)

// The instance a test server stands as (DM-238): as the machine says it.
const instance = computed(() => {
  const product = head.value?.components?.product
  return product && !('unmeasured' in product) ? (product.instance ?? null) : null
})

// Who put the instance and when (DM-241: the machine says the run --
// `instance_set`; the person is the Panel's, by the run's starter).
const instanceSet = computed((): string | null => {
  const product = head.value?.components?.product
  const set = product && !('unmeasured' in product) ? product.instance_set : undefined
  if (!set) return null
  const run = runs.value.find((r) => r.run_id === set.run_id)
  const by = run ? who(run) : t(`comp.instance.via.${set.via}`)
  return t('comp.instance.set', {
    who: by,
    when: dayAndTime(set.at, t, locale.value, new Date(), true),
  })
})

const whole = computed(() => (known.value ? serverBoard(known.value) : { groups: [] }))
// DM-228: "take a backup" is the backups' block's (the mock-up approved) --
// the same act and window, out of the actions' data
const takeAct = computed(
  () => whole.value.groups.flatMap((g) => g.acts).find((act) => act.id === 'backup') ?? null,
)
// changed by DM-328: a product's command is in the card of its stack
const board = computed(() => ({
  ...whole.value,
  groups: whole.value.groups
    .map((g) => ({
      ...g,
      acts: g.acts.filter(
        (act) => act.id !== 'backup' && act.id !== 'rollback' && g.group !== 'commands',
      ),
    }))
    .filter((g) => g.acts.length > 0 || g.notes.length > 0),
}))

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

// Queued from a window: the command's screen, at once. Several (a copy of
// each chosen database, DM-238) -- a command each, the screen of the first.
// DM-228: whether the person has the button of a verb on this server
function mayVerb(verb: string): boolean {
  return (buttons.value ?? []).some((button) => button.verb === verb)
}

// DM-252: who may remove the server -- the permission `servers` of its project
const removing = ref(false)
const mayRemove = computed(() => {
  const found = head.value
  const mine = me.value
  if (!found || !mine) return false
  return (
    mine.is_superadmin ||
    mine.projects.some(
      (p) => p.project.id === found.project.id && p.permissions.includes('servers'),
    )
  )
})

async function removalQueued(): Promise<void> {
  removing.value = false
  await load()
}

// DM-406: "Reinstall the server" -- the permission `servers`, as the
// removal; the server then waits for its box, its one command shown
const reinstalling = ref(false)
const reinstalled = ref<Connection | null>(null)
const connectShown = ref(0)
async function reinstallMade(made: Connection): Promise<void> {
  reinstalling.value = false
  reinstalled.value = made
  connectShown.value += 1
  await load()
}

// DM-246, the board "Установка": an installation running and none green yet
const firstInstall = computed(
  () =>
    runs.value.some((run) => run.verb === 'install' && run.running) &&
    !runs.value.some((run) => run.verb === 'install' && run.verdict?.result === 'green'),
)

// DM-246: "repeat the installation" of the card -- a new install queued
async function retryInstall(): Promise<boolean> {
  try {
    await queue('install', [{}])
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

// "Apply on the server" of the window (DM-310). Changed by FIX DM-344: the
// page stays -- the strip and the card show the apply going, step by step;
// a second press while the first goes sends nothing; an apply the Panel
// refuses because one is queued or going (409, with its `id`) is followed,
// not shown as an error.
let applySent = false
async function applyPassport(): Promise<boolean | null> {
  if (applySent) return null
  applySent = true
  applyError.value = null
  try {
    let command: string | null
    try {
      const made = await api.post<CommandRow>(apiPath`${base()}/passport/apply`, {
        confirmed: true,
      })
      command = made.id
    } catch (failure: unknown) {
      if (!(failure instanceof ApiError && failure.status === 409)) throw failure
      const id = failure.beside['id']
      if (typeof id !== 'string') {
        await loadChanges()
        if (!changes.value?.running) throw failure
      }
      command = typeof id === 'string' ? id : (changes.value?.running?.command_id ?? null)
    }
    closeApply()
    await loadChanges()
    if (!goes.value) void follow(command, changes.value?.running?.run_id ?? null)
    return null
  } catch (failure: unknown) {
    applyError.value = failure
    return false
  } finally {
    applySent = false
  }
}

// DM-394: an update refused because one of the server goes -- the page of
// the one going, as "Apply" leads (no error shown): its command's, or the
// run's of the console (`run_url`); false -- another refusal.
async function goingPage(failure: unknown): Promise<boolean> {
  if (!(failure instanceof ApiError && failure.status === 409)) return false
  const id = failure.beside['id']
  if (typeof id === 'string') {
    open.value = null
    await router.push({ name: 'command', params: { serverId: props.serverId, commandId: id } })
    return true
  }
  const url = failure.beside['run_url']
  const runId = typeof url === 'string' ? url.split('/runs/')[1] : undefined
  if (!runId) return false
  open.value = null
  await router.push({ name: 'run', params: { serverId: props.serverId, runId } })
  return true
}

async function queue(verb: string, all: Record<string, unknown>[]): Promise<void> {
  if (verb === PASSPORT) return intoPassport(all)
  const made: CommandRow[] = []
  for (const args of all) {
    try {
      made.push(
        await api.post<CommandRow>(apiPath`${base()}/commands`, { verb, args, confirmed: true }),
      )
    } catch (failure: unknown) {
      if (made.length === 0 && (await goingPage(failure))) return
      throw failure
    }
  }
  const first = made[0]
  open.value = null
  if (first) {
    await router.push({
      name: 'command',
      params: { serverId: props.serverId, commandId: first.id },
    })
  }
}

type Look = 'ok' | 'warn' | 'err'
const state = computed((): { look: Look; key: string } => {
  const found = head.value
  if (found === null) return { look: 'warn', key: 'w.state.unknown' }
  // DM-241: a server waiting for its box -- nothing is wrong with it
  if (found.connected === false) return { look: 'warn', key: 'connect.waits' }
  if (found.reasons.includes('no-heartbeat')) return { look: 'err', key: 'w.state.offline' }
  // changed by DM-241: an update of the machine is no reason for attention
  if (attentionOf(found).length > 0) return { look: 'warn', key: 'w.state.attention' }
  if (found.heartbeat_at === null) return { look: 'warn', key: 'w.state.unknown' }
  return { look: 'ok', key: 'w.state.ok' }
})
const offline = computed(() => head.value?.reasons.includes('no-heartbeat') ?? false)

// Who started a run, as the canvas writes it: "вы", a name, "автоматически".
function who(run: RunRow): string {
  const by = run.started_by
  if (by.kind === 'person')
    return viaMark(by.user_id === me.value?.user.id ? t('w.by.you') : (by.name ?? ''), by.via, t)
  return t(`w.by.${by.kind}`)
}

// The news of a machine update: while the update is the server's last action.
const news = computed(() => {
  const found = head.value
  const update = found?.machine_update
  if (!found || !update || found.verdict?.run_id !== update.run_id) return null
  const run = runs.value.find((r) => r.run_id === update.run_id) ?? null
  return { update, run }
})

const disk = computed(() => head.value?.resources?.disk[0] ?? null)
const memory = computed(() => head.value?.resources?.memory ?? null)

// A run's line: the verb's word; a machine update -- "до 0.1.13".
function runTitle(run: RunRow): string {
  if (!run.verb) return t('fleet.no_data')
  const action = historyTitle(run.verb, run.args)
  if (action) return say(action)
  const done = verbWord(run.verb, 'done', t, te)
  const update = head.value?.machine_update
  return update?.to && update.run_id === run.run_id
    ? t('run.done_to', { done, to: update.to })
    : done
}

// What a run found, by its facts (DM-238): the history's phrase.
function runSays(run: RunRow): Outcome | null {
  return outcomeOf(run.verb, run.verdict?.result ?? null, run.findings ?? null, {
    product: head.value?.project.name ?? '',
    when: (moment: string) => dayAndTime(moment, t, locale.value, new Date(), true),
    size: (bytes: number) => sizeOf(bytes, t, locale.value),
    step: (name: string) => stepWord(name, locale.value),
    code: (code: string, params: Record<string, unknown>) => codeText(locale.value, code, params),
  })
}

function runRing(run: RunRow): string {
  if (run.running) return 'run'
  // an empty outcome of a green run (copies off, nothing to save) is yellow
  if (run.verdict?.result === 'green' && runSays(run)?.look === 'half') return 'half'
  return ringOf(run.verdict?.result ?? null)
}

// Whose a command of the queue is: mine is said, another's is not named by
// the API; one an AI assistant gave is marked (DM-249).
function byOf(command: CommandRow): string {
  return viaMark(command.requested_by === me.value?.user.id ? t('w.by.you') : '', command.via, t)
}

// The server's own facts beside the version (the mock-up's three, and by the
// owner's word 22.12 the rest the server says of itself): the link, the
// machine, the certificate and from when it renews, the disk, the memory,
// when the box measured itself -- a value and a word under it.
const LOW_SHARE = 0.1
function roomWord(free: number, total: number): string {
  return total > 0 && free / total < LOW_SHARE ? t('server.room_low') : t('server.room_fine')
}
const stats = computed(() => {
  const found = head.value
  if (!found) return []
  return [
    {
      id: 'link',
      label: t('fleet.heartbeat'),
      value: found.heartbeat_at ? ago(found.heartbeat_at, t) : t('fleet.no_data'),
      note: '',
    },
    {
      id: 'machine',
      label: t('fleet.machine'),
      value: found.machine_version ? `v${found.machine_version}` : t('fleet.no_data'),
      note: '',
    },
    {
      id: 'ssl',
      label: t('server.ssl'),
      value: found.ssl
        ? t('server.until', { date: date(found.ssl.expires, locale.value) })
        : t('fleet.no_data'),
      note:
        found.ssl && found.ssl.renews_from !== null
          ? t('server.renews_from', { date: date(found.ssl.renews_from, locale.value) })
          : '',
    },
    {
      id: 'disk',
      label: t('server.disk'),
      value: diskLine.value,
      note: disk.value ? roomWord(disk.value.free_bytes, disk.value.total_bytes) : '',
    },
    {
      id: 'memory',
      label: t('server.memory'),
      value: memoryLine.value,
      note: memory.value
        ? memory.value.total_bytes > 0 &&
          memory.value.available_bytes / memory.value.total_bytes < LOW_SHARE
          ? t('server.memory_low')
          : t('server.memory_fine')
        : '',
    },
    {
      id: 'measured',
      label: t('server.measured'),
      value: found.measured_at ? ago(found.measured_at, t) : t('fleet.no_data'),
      note: '',
    },
  ]
})
// when the version that runs was put: the last update that went well
const since = computed(() => {
  const last = lastUpdate.value
  return last && last.result.look === 'done' && last.when
    ? dayAndTime(last.when, t, locale.value, new Date())
    : null
})

// --- "Do something": the groups of the board, the product's under its stack ----
// the product as a whole: its tests, and the restart and stop of its one entry
const productWhole = computed((): Act[] => {
  const found = known.value
  if (!found || !product.value) return []
  const entries = stacksOf(found, 'product').flatMap((s) => s.entries ?? [])
  const tests = testAct(found)
  const [only] = entries
  return [
    ...(tests ? [tests] : []),
    ...(entries.length === 1 && only ? entryActs(found, only) : []),
  ]
})
const doGroups = computed(() => {
  const groups = board.value.groups
    .filter((g) => g.group !== 'danger')
    .map((g) => ({ ...g, title: t(`w.group.${g.group}`) }))
  if (productWhole.value.length > 0 && !groups.some((g) => g.group === 'product')) {
    groups.unshift({ group: 'product', acts: [], notes: [], title: '' })
  }
  // the mock-up's order: the product's, the data's, the server's; the rest after
  const place = (group: string): number => {
    const at = ['product', 'data', 'server'].indexOf(group)
    return at < 0 ? 99 : at
  }
  groups.sort((one, other) => place(one.group) - place(other.group))
  return groups.map((g) => ({
    ...g,
    title: g.group === 'product' && productName.value ? productName.value : g.title,
    acts: g.group === 'product' ? [...productWhole.value, ...g.acts] : g.acts,
  }))
})
const dangerActs = computed(() => board.value.groups.find((g) => g.group === 'danger')?.acts ?? [])

// --- the product's commands: one chosen, "Run" opens its window ------------------
const commandId = ref('')
watch(
  productCommands,
  (acts) => {
    if (!acts.some((act) => act.id === commandId.value)) commandId.value = acts[0]?.id ?? ''
  },
  { immediate: true },
)
function runCommand(): void {
  const act = productCommands.value.find((a) => a.id === commandId.value)
  if (act) open.value = act
}
const commandsUnread = computed(
  () => mayVerb('verb') && installed.value !== null && installed.value.state !== 'read',
)

// --- the strip of an apply: how far it is, its window by the button alone -----
const applyNow = computed(() => (goes.value && going.value ? stepNow(going.value.steps) : null))
const applyProgress = computed(() =>
  goes.value && going.value ? progressOf(going.value.steps) : null,
)
function openApply(): void {
  applyError.value = null
  brandOnly.value = false
  serviceOnly.value = null
  applying.value = true
}
function watchApply(): void {
  void openUpdate('product', productName.value)
}
</script>

<template>
  <main class="wrap server">
    <p v-if="missingServer" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="sv-head">
        <RouterLink class="back" :to="{ name: 'fleet' }">‹ {{ t('menu.fleet') }}</RouterLink>
        <div v-if="head" class="sv-top">
          <div class="sv-id">
            <div class="sv-title">
              <h1 data-test="server-name">{{ head.name }}</h1>
              <span class="pill" :class="state.look" data-test="server-state"
                >● {{ t(state.key) }}</span
              >
            </div>
            <p class="sv-sub" data-test="head">
              {{ head.project.name }} ·
              {{ t('server.role_server', { role: t(`w.role.${head.role}`) })
              }}<template v-if="instance">
                · {{ t('comp.instance.now') }} <b data-test="instance">{{ instance }}</b
                ><span v-if="instanceSet" data-test="instance-set"
                  >, {{ instanceSet }}</span
                ></template
              ><template v-if="head.connected !== false">
                ·
                <CopyValue
                  v-if="head.ip"
                  :text="head.ip"
                  :title="t('server.copy_ip')"
                  test-id="copy-ip"
                /><span v-else data-test="ip-value">{{ t('fleet.no_data') }}</span></template
              >
            </p>
            <p v-if="domains.length" class="sv-sub sv-domains" data-test="domains">
              <template v-for="d in domains" :key="d.name">
                <a
                  v-if="d.href"
                  :href="d.href"
                  :title="d.name"
                  target="_blank"
                  rel="noopener"
                  :data-test="`domain-${d.name}`"
                  >{{ d.host }}</a
                >
                <span v-else :title="d.name" :data-test="`domain-${d.name}`">{{ d.host }}</span>
              </template>
            </p>
          </div>
          <!-- DM-323 (Р4): the server in one text for an AI; the owner's word
               22.12 -- it is of the whole page, so in the page's corner -->
          <span v-if="known" class="sv-ai"><CopyForAi :load="textForAi" /></span>
        </div>
      </div>
      <ApiErrorNote v-if="error" :error="error" />
      <!-- the page being read: the card's shape, empty -->
      <section v-if="head === null && !error" class="pcard" aria-busy="true" data-test="loading">
        <div class="id">
          <span class="skeleton" style="width: 90px"></span>
          <span class="skeleton" style="width: 220px; height: 44px"></span>
          <span class="skeleton" style="width: 160px"></span>
        </div>
      </section>
      <template v-if="head">
        <p v-if="restarting" class="note warn" data-test="restarting">{{ t('restart.note') }}</p>
        <!-- DM-323 (FIX2 DM-309): the checks the passport turns off -->
        <p v-if="head.checks_off?.length" class="hint-note" data-test="checks-off">
          {{ t('server.checks_off', { list: head.checks_off.join(', ') }) }}
        </p>

        <div v-if="news" class="news" data-test="machine-news">
          <div>
            <b v-if="news.update.from && news.update.from === news.update.to">{{
              t('server.news.stood', { to: news.update.to })
            }}</b>
            <b v-else-if="news.update.from"
              >{{ t('server.news.updated_from', { from: news.update.from, to: news.update.to }) }}
            </b>
            <b v-else>{{ t('server.news.updated_to', { to: news.update.to }) }}</b>
            <span
              ><template v-if="news.run"
                >{{ dayAndTime(news.run.ended_at, t, locale, new Date(), true) }} ·
                {{ t('server.news.by', { who: who(news.run) }) }} · </template
              ><RouterLink :to="{ name: 'run', params: { serverId, runId: news.update.run_id } }">{{
                t('server.news.details')
              }}</RouterLink></span
            >
          </div>
        </div>

        <div v-if="attentionOf(head).length" class="note warn" data-test="reasons">
          <span v-for="reason in attentionOf(head)" :key="reason">{{
            t(`w.reason.${reason}`)
          }}</span>
        </div>

        <!-- DM-246, the board "Установка": the installation going or stopped -->
        <InstallState
          :server-id="serverId"
          :runs="runs"
          :product="head.project.name"
          :retry="retryInstall"
        />
        <KeyWaitNote v-if="keyWait" :wait="keyWait" :server-id="serverId" :check="keyCheck" />
        <!-- DM-252: the removal the server waits for -- going, or failed -->
        <section
          v-if="head.removal"
          class="hint-note"
          :class="{ err: head.removal.result === 'red' }"
          data-test="removal"
        >
          <b v-if="head.removal.result === 'red'">{{ t('remove.failed') }}</b>
          <b v-else>{{ t('remove.going') }}</b>
          <RouterLink
            :to="{ name: 'command', params: { serverId, commandId: head.removal.command } }"
            data-test="removal-command"
            >{{ t('remove.run') }}</RouterLink
          >
        </section>
        <!-- DM-246 (B4): the server runs on an older copy of its passport -->
        <section v-if="head.old_copy" class="hint-note old-copy" data-test="old-copy">
          <b>{{
            t('install.old_copy', {
              running: head.old_copy.running,
              newest: head.old_copy.newest,
              why: head.old_copy.why ?? t('install.old_copy_unknown'),
            })
          }}</b>
        </section>
        <!-- FIX DM-344: an apply or an update queued or going -- how far it is,
             in words; no Apply while it goes -->
        <section
          v-if="changes?.running || goes"
          class="strip blue"
          role="status"
          data-test="apply-running"
        >
          <span class="spin" aria-hidden="true"></span>
          <div class="t">
            <strong>{{ t('apply.running') }}</strong>
            <span data-test="apply-step"
              ><template v-if="applyNow"
                >{{
                  applyNow.of
                    ? t('update.card_step_of', { n: applyNow.at, of: applyNow.of })
                    : t('update.card_step', { n: applyNow.at })
                }}
                · {{ stepWord(applyNow.name, locale) }}</template
              ><template v-else>{{ t('update.waits') }}</template></span
            >
          </div>
          <button type="button" class="lk go" data-test="apply-watch" @click="watchApply">
            {{ t('update.watch') }}
          </button>
          <div
            class="bar"
            :class="{ unsure: applyProgress === null }"
            role="progressbar"
            :aria-label="t('apply.running')"
          >
            <i
              :style="
                applyProgress === null
                  ? undefined
                  : { width: `${Math.round(applyProgress * 100)}%` }
              "
            ></i>
          </div>
        </section>
        <!-- DM-310: the passport saved and not applied -- the one way to the
             window "Apply on the server" -->
        <section
          v-else-if="changes?.state === 'pending' || head.old_copy"
          class="strip"
          data-test="apply-bar"
        >
          <div class="t">
            <strong>{{ t('apply.not_applied', { n: notApplied }) }}</strong>
            <span>{{ t('apply.waits') }}</span>
          </div>
          <button type="button" class="btn md main" data-test="apply-open" @click="openApply">
            {{ t('apply.apply') }}
          </button>
        </section>
      </template>

      <!-- DM-344: the server's page -- Overview and its passport, a tab each -->
      <nav v-if="head" class="ptabs" data-test="tabs">
        <RouterLink
          :to="{ name: 'server', params: { serverId } }"
          :class="{ on: tab === 'overview' }"
          data-test="tab-overview"
          >{{ t('server.tab.overview') }}</RouterLink
        >
        <RouterLink
          :to="{ name: 'server', params: { serverId }, query: { tab: 'passport' } }"
          :class="{ on: tab === 'passport' }"
          data-test="tab-passport"
          >{{ t('server.tab.passport') }}</RouterLink
        >
      </nav>
      <PassportTab
        v-if="head && tab === 'passport'"
        :server-id="serverId"
        :cards="cardStacks"
        :product="productStack"
        :versions="cardVersions"
      />
      <template v-else>
        <!-- DM-241: a server waiting for its box: its command and the wait, and
           nothing of what is installed or of actions yet -->
        <!-- DM-406: the window of the reinstall, of a server connected or waiting -->
        <ReinstallServer
          v-if="reinstalling && head"
          :server-id="serverId"
          :name="head.name"
          :connected="head.connected !== false"
          :panel="head.panel === true"
          @close="reinstalling = false"
          @made="reinstallMade"
        />
        <template v-if="head && head.connected === false">
          <ConnectBox :key="connectShown" :server-id="serverId" :connection="reinstalled" />
          <!-- DM-406: pressed again -- another backup or kind, a new command -->
          <div v-if="mayRemove" class="btns">
            <button
              type="button"
              class="btn"
              data-test="reinstall-server"
              @click="reinstalling = true"
            >
              {{ t('reinstall.open') }}…
            </button>
          </div>
        </template>
        <template v-else-if="head">
          <!-- the product's card -- its version, its one Update, the
               certificate, the disk and the memory -->
          <ProductCard
            v-if="product"
            :name="productName"
            :running="runningOf(product)"
            :newer="newer"
            :compared="compared"
            :going="going"
            :last="lastUpdate"
            :since="since"
            :done-note="doneNote"
            :may-update="mayUpdate"
            :may-roll-back="rollbackAct !== null"
            :ai="textForAi"
            @update="openUpdate('product', productName)"
            @watch="openUpdate('product', productName)"
            @again="openUpdate('product', productName)"
            @rollback="rollbackAct && (open = rollbackAct)"
            @setting="toSetting"
          >
            <dl class="stats" data-test="facts">
              <div v-for="s in stats" :key="s.id" class="stat" :data-test="s.id">
                <dt>{{ s.label }}</dt>
                <dd>{{ s.value }}</dd>
                <small v-if="s.note">{{ s.note }}</small>
              </div>
            </dl>
          </ProductCard>
          <section v-else class="pcard" data-test="facts-card">
            <dl class="stats" data-test="facts">
              <div v-for="s in stats" :key="s.id" class="stat" :data-test="s.id">
                <dt>{{ s.label }}</dt>
                <dd>{{ s.value }}</dd>
                <small v-if="s.note">{{ s.note }}</small>
              </div>
            </dl>
          </section>
          <!-- the parts, a tile each -- a newer version and its Update -->
          <div v-if="parts.length || brandTile" class="ptiles" data-test="tiles">
            <div
              v-for="part in parts"
              :key="part.stack"
              class="ptile"
              :class="{ fresh: head.role === 'test' && partNewer(part) }"
              :data-test="`tile-${part.stack}`"
            >
              <span class="nm">{{ part.stack }}</span>
              <span class="ver">{{ releaseOf(part.release) ?? t('fleet.no_data') }}</span>
              <span
                v-if="head.role !== 'test'"
                class="say mu"
                :data-test="`tile-follows-${part.stack}`"
                >{{ t('update.follows', { product: productName }) }}</span
              >
              <template v-else-if="partNewer(part)">
                <span class="say ac">{{
                  t('update.is_out_part', { version: partNewer(part) })
                }}</span>
                <button
                  v-if="mayUpdate"
                  type="button"
                  class="btn main"
                  :data-test="`button-update-${part.stack}`"
                  @click="openUpdate('part', part.stack)"
                >
                  {{ t('update.open') }}
                </button>
              </template>
              <span v-else class="say">{{ t('update.up_to_date') }}</span>
            </div>
            <div
              v-if="brandTile"
              class="ptile"
              :class="{ fresh: brandTile.act }"
              data-test="tile-packages"
            >
              <span class="nm">{{ PACKAGES }}</span>
              <span
                v-for="row in brandTile.slots"
                :key="row.slot"
                class="slot"
                :data-test="`tile-slot-${row.slot}`"
              >
                <span>{{ row.slot }}</span> <b>{{ row.version }}</b>
              </span>
              <template v-if="brandTile.act">
                <span class="say ac">{{ t('update.newer_code') }}</span>
                <button
                  type="button"
                  class="btn main"
                  data-test="tile-update-packages"
                  @click="brandTile.act && openAct(brandTile.act)"
                >
                  {{ t('update.open') }}
                </button>
              </template>
              <span v-else-if="brandTile.unknown" class="say mu" data-test="brand-off">{{
                brandTile.unknown
              }}</span>
              <span v-else class="say">{{ t('update.up_to_date') }}</span>
            </div>
          </div>
          <!-- DM-338: what a stack's /health warns of, a strip a stack -->
          <template v-for="part in head.stacks ?? []" :key="part.stack">
            <StackWarnings
              :warned="warnedOf(head, part.stack)"
              :stack="part.stack"
              :server-id="serverId"
            />
          </template>
          <InsideBox
            v-if="known"
            :known="known"
            :no-parts="firstInstall"
            :extra="extraStacks"
            :reached="changes?.reached"
            @open="openAct"
          />
          <div class="cols">
            <section class="box wide dobox" data-test="do-something">
              <h2>{{ t('server.actions') }}</h2>
              <p v-if="doGroups.length === 0" class="txt" data-test="no-buttons">
                {{ t('server.no_actions') }}
              </p>
              <div data-test="buttons" class="dobox stack-groups">
                <div
                  v-for="g in doGroups"
                  :key="g.group"
                  class="dogrp"
                  :data-test="`group-${g.group}`"
                >
                  <span class="glabel">{{ g.title }}</span>
                  <div class="atiles">
                    <button
                      v-for="act in g.acts"
                      :key="act.id"
                      type="button"
                      class="atile"
                      :disabled="act.off !== null"
                      :data-test="`button-${act.id}`"
                      @click="openAct(act)"
                    >
                      <b>{{ say(act.label) }}</b>
                      <span :data-test="`why-${act.id}`"
                        >{{ act.off ? say(act.off) : act.why ? say(act.why) : ''
                        }}<template v-if="act.tag"> · {{ say(act.tag) }}</template></span
                      >
                    </button>
                    <!-- what is not a button now, and why: a tile that does nothing -->
                    <div v-for="note in g.notes" :key="note.key" class="atile off" data-test="note">
                      <span>{{ say(note) }}</span>
                    </div>
                  </div>
                </div>
              </div>
              <div
                v-if="dangerActs.length || mayRemove"
                class="dogrp danger"
                data-test="group-danger"
              >
                <span class="glabel">{{ t('w.group.danger') }}</span>
                <div class="btns">
                  <button
                    v-for="act in dangerActs"
                    :key="act.id"
                    type="button"
                    class="btn"
                    :disabled="act.off !== null"
                    :title="act.off ? say(act.off) : act.why ? say(act.why) : undefined"
                    :data-test="`button-${act.id}`"
                    @click="openAct(act)"
                  >
                    {{ say(act.label) }}…
                  </button>
                  <!-- DM-252: the removal of the server -->
                  <button
                    v-if="mayRemove && !head.removal"
                    type="button"
                    class="btn"
                    data-test="remove-server"
                    @click="removing = true"
                  >
                    {{ t('remove.open') }}…
                  </button>
                  <!-- DM-406: the reinstall, beside the removal -->
                  <button
                    v-if="mayRemove"
                    type="button"
                    class="btn"
                    data-test="reinstall-server"
                    @click="reinstalling = true"
                  >
                    {{ t('reinstall.open') }}…
                  </button>
                </div>
              </div>
              <RemoveServer
                v-if="removing"
                :server-id="serverId"
                :name="head.name"
                :store="me?.store ?? ''"
                @close="removing = false"
                @queued="removalQueued"
              />
            </section>
            <div class="side">
              <!-- DM-325: the auto-update of a test server -->
              <AutoUpdateBox
                v-if="head.role === 'test'"
                :server-id="serverId"
                :editable="mayVerb('update')"
                :branch="productRef"
                @now="openUpdate('product', productName)"
              />
              <!-- the commands the product gives this server (DM-323) -->
              <section
                v-if="productCommands.length || commandsUnread"
                class="box"
                data-test="group-commands"
              >
                <h2>{{ t('w.group.commands') }}</h2>
                <p class="txt">{{ t('server.product_commands_lead', { product: productName }) }}</p>
                <form v-if="productCommands.length" class="frow" @submit.prevent="runCommand">
                  <label
                    >{{ t('server.command') }}
                    <select v-model="commandId" data-test="command-select">
                      <option
                        v-for="act in productCommands"
                        :key="act.id"
                        :value="act.id"
                        :data-test="`button-${act.id}`"
                      >
                        {{ say(act.label) }}{{ act.tag ? ` · ${say(act.tag)}` : '' }}
                      </option>
                    </select>
                  </label>
                  <button type="submit" class="btn main" data-test="command-run">
                    {{ t('server.command_run') }}
                  </button>
                </form>
                <!-- DM-323: the product's commands not read yet -- the person asks -->
                <p v-if="commandsUnread && installed" class="txt" data-test="commands-unread">
                  <template v-if="installed.state === 'reading'"
                    ><span class="spin small"></span>
                    {{ t('server.commands_reading', { ref: installed.ref }) }}</template
                  >
                  <template v-else-if="installed.state === 'unavailable'">{{
                    t('server.commands_unavailable', { ref: installed.ref })
                  }}</template>
                  <template v-else
                    >{{ t('server.commands_unread', { ref: installed.ref }) }}
                    <LiveButton :act="readVerbs" test-id="commands-read">{{
                      t('server.commands_read')
                    }}</LiveButton></template
                  >
                </p>
              </section>
              <!-- DM-312: a search in the logs of the whole server -->
              <LogSearch v-if="mayVerb('logs-find')" :server-id="serverId" :stacks="searchStacks" />
            </div>
          </div>
        </template>
        <!-- DM-228: the server's backups, the restore, the manual way -->
        <BackupsBox
          v-if="head && head.connected !== false"
          :server-id="serverId"
          :name="head.name"
          :role="head.role"
          :may-restore="mayVerb('restore')"
          :take="takeAct"
          :queue="queue"
          @take="open = $event"
        />

        <section v-if="head && head.connected !== false" class="box hist" data-test="history">
          <h2>{{ t('server.runs') }}</h2>
          <p v-if="runs.length + pending.length === 0" class="txt" data-test="no-runs">
            {{ t('server.no_runs') }}
          </p>
          <div data-test="runs">
            <div
              v-for="command in pending"
              :key="command.id"
              class="hrow"
              :data-test="`pending-${command.id}`"
            >
              <span class="wt"
                ><span class="d run" aria-hidden="true">●</span>
                <RouterLink :to="{ name: 'command', params: { serverId, commandId: command.id } }">
                  {{ verbWord(command.verb, 'done', t, te) }}
                </RouterLink>
                <small> · {{ t('cmd.waiting') }}</small></span
              >
              <span class="wn"
                >{{ ago(command.requested_at, t)
                }}<template v-if="byOf(command)"> · {{ byOf(command) }}</template></span
              >
            </div>
            <div
              v-for="run in runs"
              :key="run.run_id"
              class="hrow"
              :data-test="`run-${run.run_id}`"
            >
              <span class="wt"
                ><span class="d" :class="runRing(run)" aria-hidden="true">●</span>
                <RouterLink :to="{ name: 'run', params: { serverId, runId: run.run_id } }">
                  {{ runTitle(run) }}
                </RouterLink>
                <small v-if="run.running" data-test="running"> · {{ t('server.running') }}</small>
                <small v-else-if="runSays(run)" data-test="says">
                  · {{ say(runSays(run)!.title) }}</small
                >
                <small v-else-if="run.run_id === behindRun" data-test="behind">
                  · {{ t('server.behind_branch') }}</small
                >
                <small v-else-if="run.verdict && run.verdict.result !== 'green'">
                  · {{ t(`w.result.${run.verdict.result}`) }}</small
                >
                <small v-if="run.verdict && !run.verdict.verified">
                  · {{ t('fleet.unverified') }}</small
                ></span
              >
              <span class="wn">
                {{ dayAndTime(run.ended_at ?? run.started_at, t, locale) }}
                <template v-if="between(run.started_at, run.ended_at) !== null">
                  · {{ length(between(run.started_at, run.ended_at), t) }}</template
                >
                <template v-if="who(run)"> · {{ who(run) }}</template>
              </span>
            </div>
          </div>
        </section>
      </template>
      <!-- DM-344: the update of the product or of one part, and its going -->
      <UpdateWindow
        v-if="updating && head"
        :server-id="serverId"
        :subject="updating.stack"
        :kind="updating.kind"
        :product="productName"
        :role="head.role"
        :choices="updating.choices"
        :install="updating.install"
        :going="going"
        :error="updateError"
        :starting="starting"
        @go="startUpdate"
        @close="closeUpdate"
      />
      <!-- changed by DM-323 (Р5): from the packages' button -- they alone -->
      <ApplyWindow
        v-if="applying && head"
        :version="brandOnly ? null : (changes?.version ?? null)"
        :changes="brandOnly ? brandChanges : serviceOnly ? serviceRows : (changes?.changes ?? null)"
        :also="serviceOnly ? otherRows : 0"
        :error="applyError"
        :apply="brandOnly ? applyBrand : applyPassport"
        @close="closeApply"
      />
      <!-- DM-338: the new warnings of the server's stacks -->
      <ModalWindow
        v-if="newWarnings.length"
        :title="t('warned.window')"
        test-id="warnings-window"
        @close="seenWarnings"
      >
        <div class="mb">
          <div
            v-for="found in newWarnings"
            :key="found.stack"
            class="ybox"
            :data-test="`new-warnings-${found.stack}`"
          >
            <b>{{ t('warned.says', { stack: found.stack }) }}</b>
            <p v-for="line in found.lines" :key="line" data-test="new-warning">{{ line }}</p>
          </div>
        </div>
        <div class="mf">
          <button type="button" class="btn main" data-test="warnings-seen" @click="seenWarnings">
            {{ t('warned.seen') }}
          </button>
        </div>
      </ModalWindow>
      <PassportWindows />
      <ActionDialog
        v-if="open"
        :key="open.id"
        :act="open"
        :offline="offline"
        :queue="queue"
        @close="open = null"
      />
    </template>
  </main>
</template>

<style scoped>
.stack-groups {
  display: flex;
  flex-direction: column;
}
.strip.blue .spin {
  margin-top: 2px;
}
</style>
