<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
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
import CardKeys from '../components/CardKeys.vue'
import PassportWindows from '../components/PassportWindows.vue'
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
import { attentionOf, awaitingFresh, warnedOf, type FleetServer } from '../fleet'
import { rememberLines, rememberedLines, warningsKey } from '../remembered'
import ModalWindow from '../components/ModalWindow.vue'
import { PASSPORT, productAct, releaseOf } from '../components'
import { mayEdit, shown, type Declared, type Passport, type ProductVerb } from '../passport'
import { stackCards } from '../cards'
import { CARD_OPENED, PASSPORT_EDIT, createPassportEdit } from '../passportEdit'
import { unanswered } from '../restart'
import type { KeyWait } from '../run'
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
    pending.value = commands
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
provide(CARD_OPENED, passportEdit.wantDeclared)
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
// the product's commands of a stack (DM-323), in its card; one of a stack
// with no card -- in the actions, as before
const cardStacks = computed(() => [...installedStacks.value, ...extraStacks.value])
function inCard(act: Act): boolean {
  return cardStacks.value.some((stack) => act.id.startsWith(`verb-${stack}-`))
}
function cardCommands(card: string): Act[] {
  const found = known.value
  if (!found || found.server.stacks?.length === 0) return []
  return commandActs(found).filter((act) => act.id.startsWith(`verb-${card}-`))
}
const keysWindow = computed(
  () =>
    passportEdit.editing.value !== null ||
    passportEdit.secret.value !== null ||
    passportEdit.param.value !== null ||
    passportEdit.removing.value !== null,
)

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
  if (!found?.running && (real || route.query['apply'] !== undefined)) {
    applying.value = true
  }
  void loadFound()
  timer = setInterval(() => {
    void load()
    void loadKey()
  }, REFRESH_MS)
})
onBeforeUnmount(() => {
  clearInterval(timer)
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
      acts: g.acts.filter((act) => act.id !== 'backup' && !(g.group === 'commands' && inCard(act))),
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
        <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink>
        / {{ head?.name ?? '' }}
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
            ></span
          >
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
          <!-- DM-323 (Р4): the server in one text for an AI -->
          <span class="right">
            <CopyForAi :load="textForAi" />
          </span>
          <RouterLink :to="{ name: 'passport', params: { serverId } }" data-test="to-passport">{{
            t('passport.title')
          }}</RouterLink>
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
          <b>{{ t('apply.pending', { n: changes.version ?? '' }) }}</b>
          <button
            type="button"
            class="btn main big"
            data-test="apply-open"
            @click="applying = true"
          >
            {{ t('apply.go') }}
          </button>
        </section>

        <dl v-if="head.connected !== false" class="facts" data-test="facts">
          <div class="fact">
            <dt>{{ t('fleet.heartbeat') }}</dt>
            <dd>
              {{ head.heartbeat_at === null ? t('fleet.no_data') : ago(head.heartbeat_at, t) }}
            </dd>
          </div>
          <!-- DM-310: the server's address, as its box's heartbeat came -->
          <div class="fact" data-test="ip">
            <dt>{{ t('server.ip') }}</dt>
            <dd>
              <span class="mono" data-test="ip-value">{{ head.ip ?? t('fleet.no_data') }}</span>
              <CopyButton v-if="head.ip" :text="head.ip" test-id="copy-ip" />
            </dd>
          </div>
          <div class="fact">
            <dt>{{ t('fleet.machine') }}</dt>
            <dd>
              <template v-if="awaitingFresh(head)">
                <span data-test="awaiting-fresh">{{ t('fleet.awaiting_fresh') }}</span>
              </template>
              <template v-else-if="head.machine_version === null">{{
                t('fleet.no_data')
              }}</template>
              <template v-else-if="head.machine_version === head.machine_release"
                >{{ head.machine_version }} · {{ t('server.latest') }}</template
              >
              <template v-else
                >{{ head.machine_version }} ·
                {{ t('server.newer', { release: head.machine_release }) }}</template
              >
            </dd>
          </div>
          <div class="fact">
            <dt>{{ t('server.ssl') }}</dt>
            <dd>
              {{ sslLine(head) }}
            </dd>
          </div>
          <div class="fact" data-test="disk">
            <dt>{{ t('server.disk') }}</dt>
            <dd>
              {{
                disk
                  ? t('server.free_of', {
                      free: gigabytes(disk.free_bytes, locale),
                      total: gigabytes(disk.total_bytes, locale),
                    })
                  : t('fleet.no_data')
              }}
            </dd>
          </div>
          <div class="fact" data-test="memory">
            <dt>{{ t('server.memory') }}</dt>
            <dd>
              {{
                memory
                  ? t('server.free_of', {
                      free: gigabytes(memory.available_bytes, locale),
                      total: gigabytes(memory.total_bytes, locale),
                    })
                  : t('fleet.no_data')
              }}
            </dd>
          </div>
        </dl>
      </template>

      <!-- DM-241: a server waiting for its box: its command and the wait, and
           nothing of what is installed or of actions yet -->
      <ConnectBox v-if="head && head.connected === false" :server-id="serverId" />
      <div v-else-if="head" class="cols">
        <InstalledBox
          v-if="known"
          :known="known"
          :no-parts="firstInstall"
          :extra="extraStacks"
          @open="openAct"
          @search="searchIn"
        >
          <!-- DM-328: a card's body -- its keys, its commands, its logs -->
          <template #card="{ card, containers: inCard }">
            <p v-if="reachedOf(card)" class="note" :data-test="`pin-dropped-${card}`">
              {{ t('comp.service.reached', { version: reachedOf(card) }) }}
            </p>
            <CardKeys :card="card" :product="productStack" />
            <div
              v-if="cardCommands(card).length"
              class="grp card-commands"
              data-test="group-commands"
            >
              <p>{{ t('w.group.commands') }}</p>
              <div class="acts">
                <div v-for="act in cardCommands(card)" :key="act.id" class="act">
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
        <ApiErrorNote
          v-if="passportEdit.error.value && !keysWindow"
          :error="passportEdit.error.value"
        />
        <!-- DM-312: a search in the logs of the whole server -->
        <LogSearch
          v-if="mayVerb('logs-find')"
          :queue="queue"
          :containers="containers"
          :asked="searchAsked"
        />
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

      <!-- DM-325: the auto-update of a test server -->
      <AutoUpdateBox
        v-if="head && head.role === 'test' && head.connected !== false"
        :server-id="serverId"
        :editable="mayVerb('update')"
        :branch="productRef"
      />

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
            <span v-if="run.running" class="m" data-test="running">{{ t('server.running') }}</span>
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
      <!-- changed by DM-323 (Р5): from the brand's button -- the brand alone -->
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
