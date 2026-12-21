<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, inject, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  containerOf,
  commandActs,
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
import CopyButton from '../components/CopyButton.vue'
import AutoUpdateBox from '../components/AutoUpdateBox.vue'
import CopyForAi from '../components/CopyForAi.vue'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConnectBox from '../components/ConnectBox.vue'
import InstalledBox from '../components/InstalledBox.vue'
import InstallState from '../components/InstallState.vue'
import BackupsBox from '../components/BackupsBox.vue'
import LogSearch from '../components/LogSearch.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import LiveButton from '../components/LiveButton.vue'
import RemoveServer from '../components/RemoveServer.vue'
import { attentionOf, warnedOf, type FleetServer } from '../fleet'
import { remember, remembered, rememberLines, rememberedLines, warningsKey } from '../remembered'
import ModalWindow from '../components/ModalWindow.vue'
import {
  PASSPORT,
  brandAct,
  productAct,
  productOf,
  releaseOf,
  servicesOf,
  type ServiceComponent,
} from '../components'
import { mayEdit, shown, type Declared, type Passport, type ProductVerb } from '../passport'
import { stackCards } from '../cards'
import { PASSPORT_EDIT, createPassportEdit } from '../passportEdit'
import { unanswered } from '../restart'
import { STREAM, type KeyWait, type Line, type RunPage, type StreamSource } from '../run'
import { useRuntimeConfig } from '../config-key'
import {
  laterKey,
  newerOf,
  partChoices,
  productChoices,
  resultOf,
  runningOf,
  stepsOf,
  type Choice,
  type Going,
  type Result,
} from '../updates'
import type { Button, RunRow } from '../server'
import { useMeStore } from '../stores/me'
import { ago, between, date, dayAndTime, length } from '../when'
import { codeText } from '../codes'
import { historyTitle } from '../history'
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
// DM-326: the services whose passport's version the lock reached
function reachedOf(card: string): string | null {
  return changes.value?.reached?.[card] ?? null
}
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

// The branch of a test server: the passport's `product.ref`. Read once -- the
// passport is read under the lock of primer-ops; not readable -- the branch
// the last check named stands in.
async function loadBranch(): Promise<void> {
  try {
    const passport = await api.get<Passport>(apiPath`${base()}/passport`)
    if (!shown(passport)) return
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

function took(found: Declared | null): void {
  clearTimeout(reading)
  installed.value = found
  verbs.value = found?.fact?.verbs ?? null
  if (found?.state === 'reading') reading = setTimeout(() => void loadVerbs(), READ_AGAIN_MS)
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

// DM-312 (reopened): the containers of the server, `<entry>/<service>`, for
// the search in the logs; "⌕" of one opens the search in it
const containers = computed(() =>
  (head.value?.stacks ?? []).flatMap((stack) =>
    (stack.entries ?? []).flatMap((entry) =>
      (entry.services ?? []).map((service) => containerOf(entry.entry, service.service)),
    ),
  ),
)
// DM-325: the branch the product runs by, offered to the auto-update
const productRef = computed(() => {
  const product = head.value?.components?.product
  return product && 'ref' in product ? product.ref : null
})
// changed by DM-328: the containers of a card, or one container ("⌕")
const searchAsked = ref<{ containers: string[]; at: number } | null>(null)
function searchIn(containers: string | string[]): void {
  searchAsked.value = {
    containers: typeof containers === 'string' ? [containers] : containers,
    at: Date.now(),
  }
}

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
  return [
    ...(productStack.value === null ? [] : [productStack.value]),
    ...(Array.isArray(services) ? services : []).map((s) => s.stack),
    ...(head.value?.stacks ?? []).map((s) => s.stack),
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
// box's mirror -- null: not read; `live: false` -- GitHub did not answer
interface Tags {
  tags: string[]
  live: boolean
  said: string | null
}
const tags = ref<Tags | null>(null)

async function loadTags(): Promise<void> {
  try {
    tags.value = await api.get<Tags>(apiPath`${base()}/tags`)
  } catch {
    tags.value = null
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
      const now = passport.fields.find((f) => f.path.join('.') === path.join('.'))?.value
      if (now === args['value']) continue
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
  // DM-344 (Р2): "Later" -- this browser keeps the version put off
  const version = changes.value?.version
  if (version != null) remember(laterKey(props.serverId), String(version))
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
  if (head.value && head.value.role !== 'prod') void loadBranch()
  // DM-310: a passport saved and not applied -- the window at once; and when
  // the passport's page sent the person here to apply
  await loadChanges()
  // changed by DM-326: by itself only for what really changes, and never
  // while the passport is being applied
  const found = changes.value
  const real = found?.state === 'pending' && found.changes.length > 0
  // changed by DM-344 (Р2): a version put off by "Later" -- not by itself
  const putOff =
    found?.version != null && remembered(laterKey(props.serverId)) === String(found.version)
  if (!found?.running && ((real && !putOff) || route.query['apply'] !== undefined)) {
    applying.value = true
  }
  if (found?.running) void follow(found.running.command_id, found.running.run_id)
  void loadFound()
  timer = setInterval(() => {
    void load()
    void loadKey()
  }, REFRESH_MS)
})
onBeforeUnmount(() => {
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
const newer = computed(() => (product.value ? newerOf(product.value, mirrorTags.value) : null))
const parts = computed((): ServiceComponent[] => (known.value ? servicesOf(known.value) : []))
const mayUpdate = computed(() => mayVerb('update') && head.value?.connected !== false)
// the window: of the product (its stack) or of a part; null -- closed
const updating = ref<{ kind: 'product' | 'part'; stack: string; choices: Choice[] } | null>(null)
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
    const out = tags.value?.live ? tags.value.tags : mirrorTags.value
    const onBranch = head.value?.role === 'test' ? branch.value : null
    updating.value = { kind, stack, choices: productChoices(product.value, out, onBranch) }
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
    const now = passport.fields.find((f) => f.path.join('.') === edit.path.join('.'))?.value
    if (now === edit.value) continue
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
            ...asked.keep.map((stack) => ({
              path: ['services', stack, 'version'],
              value: (installed.get(stack) ?? '').replace(/^v/, ''),
            })),
          ]
        : [{ path: ['services', window_.stack, 'version'], value: asked.version.replace(/^v/, '') }]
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

// The command, then its run: the run's lines by its stream, its steps in
// words; the run over -- its result by its verdict's steps (Р5).
async function follow(command: string | null, run: string | null): Promise<void> {
  clearTimeout(waiting)
  if (!going.value) {
    going.value = {
      subject: productName.value,
      from: product.value ? runningOf(product.value) : null,
      to: '',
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
  }
})

// a part's newer version on a test server ("0.9.1 is out"), or null
function partNewer(part: ServiceComponent): string | null {
  const [first] = partChoices(part)
  return first?.note === 'newest' ? first.value : null
}
// the brand's tile: named as the passport's section of it (the owner's word
// 21.12); its slots inside it, its Update when newer code
const PACKAGES = 'packages'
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

// DM-246 (B4): "apply" from the card -- the server takes its passport now.
// Changed by DM-310: from the window "Apply on the server" alone.
async function applyPassport(): Promise<boolean> {
  applyError.value = null
  try {
    const made = await api.post<CommandRow>(apiPath`${base()}/passport/apply`, {
      confirmed: true,
    })
    await router.push({
      name: 'command',
      params: { serverId: props.serverId, commandId: made.id },
    })
    return true
  } catch (failure: unknown) {
    applyError.value = failure
    return false
  }
}

async function queue(verb: string, all: Record<string, unknown>[]): Promise<void> {
  if (verb === PASSPORT) return intoPassport(all)
  const made: CommandRow[] = []
  for (const args of all) {
    made.push(
      await api.post<CommandRow>(apiPath`${base()}/commands`, { verb, args, confirmed: true }),
    )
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
    return by.user_id === me.value?.user.id ? t('w.by.you') : (by.name ?? '')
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

function byMe(command: CommandRow): boolean {
  return command.requested_by === me.value?.user.id
}

// The certificate's line: "до 17 февраля · продлится сам".
function sslLine(found: FleetServer): string {
  if (!found.ssl) return t('fleet.no_data')
  const until = t('server.until', { date: date(found.ssl.expires, locale.value) })
  return found.ssl.renews_from === null ? until : `${until} · ${t('server.renews_itself')}`
}
</script>

<template>
  <main class="wrap server">
    <p v-if="missingServer" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'fleet' }">‹ {{ t('menu.fleet') }}</RouterLink>
      </div>
      <ApiErrorNote v-if="error" :error="error" />
      <div v-if="head === null && !error" class="facts" aria-busy="true" data-test="loading">
        <div v-for="n in 5" :key="n" class="fact"><div class="skeleton"></div></div>
      </div>
      <template v-if="head">
        <div class="head">
          <h1 class="big" data-test="server-name">{{ head.name }}</h1>
          <span class="pill" :class="state.look"><i></i>{{ t(state.key) }}</span>
          <span class="mu" data-test="head"
            >{{ t('server.of_project', { project: head.project.name }) }} ·
            {{ t(`w.role.${head.role}`)
            }}<template v-if="instance">
              · {{ t('comp.instance.now') }} <b data-test="instance">{{ instance }}</b
              ><span v-if="instanceSet" data-test="instance-set"
                >, {{ instanceSet }}</span
              ></template
            ><template v-if="head.connected !== false">
              ·
              <span class="mono" data-test="ip-value">{{ head.ip ?? t('fleet.no_data') }}</span>
              <CopyButton v-if="head.ip" :text="head.ip" test-id="copy-ip" /></template
          ></span>
          <!-- DM-238: another instance on a test server -- a bot's edit of the
               passport, after the passport moves to primer-ops (DM-205) -->
          <button
            v-if="head.role === 'test' && head.connected !== false"
            type="button"
            class="btn instance"
            disabled
            :title="t('comp.instance.later')"
            data-test="put-instance"
          >
            {{ t('comp.instance.put') }}
          </button>
        </div>
        <p v-if="restarting" class="note warn" data-test="restarting">{{ t('restart.note') }}</p>
        <!-- DM-323 (FIX2 DM-309): the checks the passport turns off -->
        <p v-if="head.checks_off?.length" class="hint-note warn" data-test="checks-off">
          {{ t('server.checks_off', { list: head.checks_off.join(', ') }) }}
        </p>

        <div v-if="news" class="news" data-test="machine-news">
          <span class="st ok"></span>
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
        <KeyWaitNote v-if="keyWait" :wait="keyWait" :server-id="serverId" />
        <!-- DM-252: the removal the server waits for -- going, or failed -->
        <section
          v-if="head.removal"
          class="hint-note"
          :class="head.removal.result === 'red' ? 'err' : 'warn'"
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
        <section v-if="head.old_copy" class="hint-note warn old-copy" data-test="old-copy">
          <div>
            <b>{{
              t('install.old_copy', {
                running: head.old_copy.running,
                newest: head.old_copy.newest,
                why: head.old_copy.why ?? t('install.old_copy_unknown'),
              })
            }}</b>
            <div class="line">
              <button
                type="button"
                class="btn main"
                data-test="old-copy-apply"
                @click="applying = true"
              >
                {{ t('apply.go') }}
              </button>
            </div>
          </div>
        </section>
        <!-- DM-326: the passport being applied -- no window, the run's link -->
        <section v-else-if="changes?.running" class="hint-note apply-bar" data-test="apply-running">
          <b>{{ t('apply.running') }}</b>
          <RouterLink
            v-if="changes.running.run_id"
            :to="{ name: 'run', params: { serverId, runId: changes.running.run_id } }"
            class="btn big"
            data-test="apply-running-link"
            >{{ t('apply.applying') }}</RouterLink
          >
          <RouterLink
            v-else-if="changes.running.command_id"
            :to="{ name: 'command', params: { serverId, commandId: changes.running.command_id } }"
            class="btn big"
            data-test="apply-running-link"
            >{{ t('apply.applying') }}</RouterLink
          >
        </section>
        <!-- DM-310: the passport saved and not applied -- one big button -->
        <section
          v-else-if="changes?.state === 'pending' && !applying"
          class="hint-note warn apply-bar"
          data-test="apply-bar"
        >
          <b>{{
            notApplied === 1
              ? t('apply.not_applied_one')
              : t('apply.not_applied_many', { n: notApplied })
          }}</b>
          <button
            type="button"
            class="btn main big"
            data-test="apply-open"
            @click="applying = true"
          >
            {{ t('apply.apply') }}
          </button>
        </section>
      </template>

      <!-- DM-344: the server's page -- Overview and its passport, a tab each -->
      <nav v-if="head" class="tabs" data-test="tabs">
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
        <ConnectBox v-if="head && head.connected === false" :server-id="serverId" />
        <template v-else-if="head">
          <!-- DM-344: the product's card (the mock-up) -- its version, its one
               Update, the certificate, the disk and the memory -->
          <ProductCard
            v-if="product"
            :name="productName"
            :running="runningOf(product)"
            :newer="newer"
            :going="going"
            :last="lastUpdate"
            :may-update="mayUpdate"
            :may-roll-back="rollbackAct !== null"
            :ai="textForAi"
            @update="openUpdate('product', productName)"
            @watch="openUpdate('product', productName)"
            @again="openUpdate('product', productName)"
            @rollback="rollbackAct && (open = rollbackAct)"
            @setting="toSetting"
          >
            <dl class="facts inline" data-test="facts">
              <div class="fact">
                <dt>{{ t('server.ssl') }}</dt>
                <dd>{{ sslLine(head) }}</dd>
              </div>
              <div class="fact" data-test="disk">
                <dt>{{ t('server.disk') }}</dt>
                <dd>{{ diskLine }}</dd>
              </div>
              <div class="fact" data-test="memory">
                <dt>{{ t('server.memory') }}</dt>
                <dd>{{ memoryLine }}</dd>
              </div>
            </dl>
          </ProductCard>
          <dl v-else class="facts inline box" data-test="facts">
            <div class="fact">
              <dt>{{ t('server.ssl') }}</dt>
              <dd>{{ sslLine(head) }}</dd>
            </div>
            <div class="fact" data-test="disk">
              <dt>{{ t('server.disk') }}</dt>
              <dd>{{ diskLine }}</dd>
            </div>
            <div class="fact" data-test="memory">
              <dt>{{ t('server.memory') }}</dt>
              <dd>{{ memoryLine }}</dd>
            </div>
          </dl>
          <!-- DM-338: what a stack's /health warns of, in a strip (the mock-up) -->
          <template v-for="part in head.stacks ?? []" :key="part.stack">
            <StackWarnings :warned="warnedOf(head, part.stack)" :stack="part.stack" />
          </template>
          <!-- DM-344: the parts, a tile each -- a newer version and its Update -->
          <div v-if="parts.length || brandTile" class="tiles" data-test="tiles">
            <div
              v-for="part in parts"
              :key="part.stack"
              class="tile box"
              :class="{ fresh: head.role === 'test' && partNewer(part) }"
              :data-test="`tile-${part.stack}`"
            >
              <p class="mu">{{ part.stack }}</p>
              <p class="v">{{ releaseOf(part.release) ?? t('fleet.no_data') }}</p>
              <p v-if="head.role !== 'test'" class="mu" :data-test="`tile-follows-${part.stack}`">
                {{ t('update.follows', { product: productName }) }}
              </p>
              <template v-else-if="partNewer(part)">
                <p class="ac">{{ t('update.is_out_part', { version: partNewer(part) }) }}</p>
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
              <p v-else class="ok">{{ t('update.up_to_date') }}</p>
            </div>
            <div v-if="brandTile" class="tile box" data-test="tile-packages">
              <p class="mu">{{ PACKAGES }}</p>
              <p
                v-for="row in brandTile.slots"
                :key="row.slot"
                class="slot-row"
                :data-test="`tile-slot-${row.slot}`"
              >
                <span>{{ row.slot }}</span> <b class="mono">{{ row.version }}</b>
              </p>
              <template v-if="brandTile.act">
                <p class="ac">{{ t('update.newer_code') }}</p>
                <button
                  type="button"
                  class="btn main"
                  data-test="tile-update-packages"
                  @click="brandTile.act && openAct(brandTile.act)"
                >
                  {{ t('update.open') }}
                </button>
              </template>
              <p v-else class="ok">{{ t('update.up_to_date') }}</p>
            </div>
          </div>
          <InstalledBox
            v-if="known"
            :known="known"
            :no-parts="firstInstall"
            :extra="extraStacks"
            @open="openAct"
            @search="searchIn"
          >
            <!-- DM-328: a card's body -- changed by DM-344: its logs; its keys
                 are the passport's tab, its commands the product's block -->
            <template #card="{ card, containers: inCard }">
              <p v-if="reachedOf(card)" class="note" :data-test="`pin-dropped-${card}`">
                {{ t('comp.service.reached', { version: reachedOf(card) }) }}
              </p>
              <button
                v-if="mayVerb('logs-find') && inCard.length"
                type="button"
                class="btn"
                :data-test="`search-card-${card}`"
                @click="searchIn(inCard)"
              >
                ⌕ {{ t('cards.search') }}
              </button>
            </template>
          </InstalledBox>
          <div class="cols">
            <div class="col">
              <section class="box">
                <h2>{{ t('server.actions') }}</h2>
                <p v-if="board.groups.length === 0" class="empty" data-test="no-buttons">
                  {{ t('server.no_actions') }}
                </p>
                <div data-test="buttons">
                  <div
                    v-for="g in board.groups"
                    :key="g.group"
                    class="grp"
                    :data-test="`group-${g.group}`"
                  >
                    <p>{{ t(`w.group.${g.group}`) }}</p>
                    <div class="acts">
                      <div v-for="act in g.acts" :key="act.id" class="act">
                        <button
                          type="button"
                          class="btn"
                          :class="{ main: act.main, danger: g.group === 'danger' }"
                          :disabled="act.off !== null"
                          :data-test="`button-${act.id}`"
                          @click="open = act"
                        >
                          {{ say(act.label) }}
                        </button>
                        <span class="why" :data-test="`why-${act.id}`"
                          >{{ act.off ? say(act.off) : act.why ? say(act.why) : ''
                          }}<span v-if="act.tag" class="tag">{{ say(act.tag) }}</span></span
                        >
                      </div>
                      <p v-for="note in g.notes" :key="note.key" class="why" data-test="note">
                        {{ say(note) }}
                      </p>
                    </div>
                  </div>
                </div>
                <!-- DM-323: the product's commands not read yet -- the person asks -->
                <p
                  v-if="mayVerb('verb') && installed && installed.state !== 'read'"
                  class="why"
                  data-test="commands-unread"
                >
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
                <!-- DM-323 (Р4): the server in one text for an AI -- changed by DM-344:
                 among the actions (the mock-up) -->
                <div class="act">
                  <CopyForAi :load="textForAi" />
                </div>
                <!-- DM-252: the removal of the server, at the end of the actions -->
                <div v-if="mayRemove && !head.removal" class="remove-line">
                  <button
                    type="button"
                    class="btn danger"
                    data-test="remove-server"
                    @click="removing = true"
                  >
                    {{ t('remove.open') }}
                  </button>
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
            </div>
            <div class="col">
              <!-- DM-325: the auto-update of a test server -->
              <AutoUpdateBox
                v-if="head.role === 'test'"
                :server-id="serverId"
                :editable="mayVerb('update')"
                :branch="productRef"
              />
              <!-- DM-344: the commands the product gives this server (DM-323) -->
              <section v-if="productCommands.length" class="box" data-test="group-commands">
                <h2>{{ t('w.group.commands') }}</h2>
                <p class="mu">{{ t('server.product_commands_lead', { product: productName }) }}</p>
                <div class="grp card-commands">
                  <div class="acts">
                    <div v-for="act in productCommands" :key="act.id" class="act">
                      <button
                        type="button"
                        class="btn"
                        :data-test="`button-${act.id}`"
                        @click="open = act"
                      >
                        {{ say(act.label) }}
                      </button>
                      <span class="why" :data-test="`why-${act.id}`"
                        >{{ act.why ? say(act.why) : ''
                        }}<span v-if="act.tag" class="tag">{{ say(act.tag) }}</span></span
                      >
                    </div>
                  </div>
                </div>
              </section>
              <!-- DM-312: a search in the logs of the whole server -->
              <LogSearch
                v-if="mayVerb('logs-find')"
                :queue="queue"
                :containers="containers"
                :asked="searchAsked"
              />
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
          @take="open = $event"
          :queue="queue"
        />

        <section v-if="head && head.connected !== false" class="box">
          <h2>{{ t('server.runs') }}</h2>
          <p v-if="runs.length + pending.length === 0" class="empty" data-test="no-runs">
            {{ t('server.no_runs') }}
          </p>
          <div data-test="runs">
            <div
              v-for="command in pending"
              :key="command.id"
              class="row"
              :data-test="`pending-${command.id}`"
            >
              <span class="spin" aria-hidden="true"></span>
              <RouterLink
                class="n"
                :to="{ name: 'command', params: { serverId, commandId: command.id } }"
              >
                {{ verbWord(command.verb, 'done', t, te) }}
              </RouterLink>
              <span class="m">{{ t('cmd.waiting') }}</span>
              <span class="r"
                >{{ ago(command.requested_at, t)
                }}<template v-if="byMe(command)"> · {{ t('w.by.you') }}</template></span
              >
            </div>
            <div v-for="run in runs" :key="run.run_id" class="row" :data-test="`run-${run.run_id}`">
              <span class="st" :class="runRing(run)"></span>
              <RouterLink class="n" :to="{ name: 'run', params: { serverId, runId: run.run_id } }">
                {{ runTitle(run) }}
              </RouterLink>
              <span v-if="run.running" class="m" data-test="running">{{
                t('server.running')
              }}</span>
              <span v-else-if="runSays(run)" class="m" data-test="says">{{
                say(runSays(run)!.title)
              }}</span>
              <span v-else-if="run.run_id === behindRun" class="m" data-test="behind">{{
                t('server.behind_branch')
              }}</span>
              <span v-else-if="run.verdict && run.verdict.result !== 'green'" class="m">{{
                t(`w.result.${run.verdict.result}`)
              }}</span>
              <span v-if="run.verdict && !run.verdict.verified" class="m">{{
                t('fleet.unverified')
              }}</span>
              <span class="r">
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
      <!-- changed by DM-323 (Р5): from the brand's button -- the brand alone -->
      <!-- DM-344: the update of the product or of one part, and its going -->
      <UpdateWindow
        v-if="updating && head"
        :server-id="serverId"
        :subject="updating.stack"
        :kind="updating.kind"
        :product="productName"
        :role="head.role"
        :choices="updating.choices"
        :going="going"
        :error="updateError"
        :starting="starting"
        @go="startUpdate"
        @close="closeUpdate"
      />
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
            class="hint-note warn"
            :data-test="`new-warnings-${found.stack}`"
          >
            <b>{{ found.stack }}</b>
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
.apply-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.btn.big {
  font-size: 15px;
  padding: 10px 22px;
}
.instance .btn {
  font-size: 12px;
  padding: 3px 10px;
}
</style>
