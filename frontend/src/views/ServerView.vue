<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import {
  containerActs,
  entryActs,
  serverBoard,
  shortRelease,
  type Act,
  type Copy,
  type Entry,
  type Known,
  type Profile,
  type Releases,
  type Service,
  type Stack,
  type Text,
} from '../actions'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ActionDialog from '../components/ActionDialog.vue'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import type { FleetServer } from '../fleet'
import { shown, type Passport } from '../passport'
import type { KeyWait } from '../run'
import type { Button, RunRow } from '../server'
import { useMeStore } from '../stores/me'
import { ago, between, date, dayAndTime, length } from '../when'
import { gigabytes, ringOf, sizeOf, verbWord } from '../words'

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
  } catch (failure: unknown) {
    if (failure instanceof ApiError && failure.status === 404) {
      missingServer.value = true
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
  if (head.value && head.value.role !== 'prod') void loadBranch()
  void loadFound()
  timer = setInterval(() => {
    void load()
    void loadKey()
  }, REFRESH_MS)
})
onBeforeUnmount(() => clearInterval(timer))

// When the last renewal by the timer failed: its end, or null.
const renewFailed = computed((): string | null => {
  const last = runs.value.find((r) => r.verb === 'ssl renew' && r.started_by.kind === 'timer')
  return last?.verdict?.result === 'red' ? (last.ended_at ?? last.started_at) : null
})

const known = computed((): Known | null => {
  if (!head.value) return null
  return {
    server: head.value,
    buttons: buttons.value,
    releases: releases.value,
    copies: copies.value,
    branch: branch.value ?? behind.value,
    behind: behind.value,
    profiles: profiles.value,
    renewFailed: renewFailed.value,
    when: (moment: string) => dayAndTime(moment, t, locale.value, new Date(), true),
    size: (bytes: number) => sizeOf(bytes, t, locale.value),
    now: new Date(),
  }
})

const board = computed(() => (known.value ? serverBoard(known.value) : { groups: [] }))

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

// Queued from a window: the command's screen, at once.
async function queue(verb: string, args: Record<string, unknown>): Promise<void> {
  const made = await api.post<CommandRow>(apiPath`${base()}/commands`, {
    verb,
    args,
    confirmed: true,
  })
  open.value = null
  await router.push({ name: 'command', params: { serverId: props.serverId, commandId: made.id } })
}

type Look = 'ok' | 'warn' | 'err'
const state = computed((): { look: Look; key: string } => {
  const found = head.value
  if (found === null) return { look: 'warn', key: 'w.state.unknown' }
  if (found.reasons.includes('no-heartbeat')) return { look: 'err', key: 'w.state.offline' }
  if (found.reasons.length > 0) return { look: 'warn', key: 'w.state.attention' }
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

function stackLine(part: Stack): string {
  if (part.services === null) return t('fleet.no_data')
  const ill = part.services.filter((s) => s.health === 'unhealthy').length
  const count = t('server.containers', { n: part.services.length })
  return ill === 0
    ? `${count} · ${t('server.healthy')}`
    : `${count} · ${t('server.ill', { n: ill })}`
}

function stackRing(part: Stack): string {
  if (part.services === null) return 'half'
  return part.services.some((s) => s.health === 'unhealthy') ? 'bad' : 'ok'
}

function serviceRing(service: Service): string {
  if (service.health === 'unhealthy' || service.state === 'dead') return 'bad'
  return service.state === 'running' ? 'ok' : 'half'
}

function serviceState(service: Service): string {
  const word = te(`ctr.state.${service.state}`) ? t(`ctr.state.${service.state}`) : service.state
  if (service.health === 'unhealthy') return `${word} · ${t('ctr.unhealthy')}`
  if (service.health === 'starting') return `${word} · ${t('ctr.starting')}`
  return word
}

// The stack whose containers are open at once: the product's root.
function isRoot(part: Stack, index: number): boolean {
  const root = releases.value?.root ?? null
  return root === null ? index === 0 : part.stack === root
}

function entriesOf(part: Stack): Entry[] {
  return part.entries ?? []
}

// A run's line: the verb's word; a machine update -- "до 0.1.13".
function runTitle(run: RunRow): string {
  if (!run.verb) return t('fleet.no_data')
  const done = verbWord(run.verb, 'done', t, te)
  const update = head.value?.machine_update
  return update?.to && update.run_id === run.run_id
    ? t('run.done_to', { done, to: update.to })
    : done
}

function runRing(run: RunRow): string {
  if (run.running) return 'run'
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
            {{ t(`w.role.${head.role}`) }}</span
          >
          <RouterLink
            class="right"
            :to="{ name: 'passport', params: { serverId } }"
            data-test="to-passport"
            >{{ t('passport.title') }}</RouterLink
          >
        </div>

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

        <div v-if="head.reasons.length" class="note warn" data-test="reasons">
          <span v-for="reason in head.reasons" :key="reason">{{ t(`w.reason.${reason}`) }}</span>
        </div>

        <KeyWaitNote v-if="keyWait" :wait="keyWait" :server-id="serverId" />

        <dl class="facts" data-test="facts">
          <div class="fact">
            <dt>{{ t('fleet.heartbeat') }}</dt>
            <dd>
              {{ head.heartbeat_at === null ? t('fleet.no_data') : ago(head.heartbeat_at, t) }}
            </dd>
          </div>
          <div class="fact">
            <dt>{{ t('fleet.machine') }}</dt>
            <dd>
              <template v-if="head.machine_version === null">{{ t('fleet.no_data') }}</template>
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

      <div v-if="head" class="cols">
        <section class="box">
          <h2>{{ t('server.stands') }}</h2>
          <p v-if="head.stacks === null" class="empty" data-test="stands">
            {{ t('fleet.no_data') }}
          </p>
          <p v-else-if="head.stacks.length === 0" class="empty" data-test="stands">
            {{ t('server.nothing_stands') }}
          </p>
          <div v-else data-test="stands">
            <template v-for="(part, index) in head.stacks" :key="part.stack">
              <div class="row stack-row" :data-test="`stack-${part.stack}`">
                <span class="st" :class="stackRing(part)"></span>
                <span class="n">{{ part.stack }}</span>
                <span class="mono mu">{{ shortRelease(part.release) ?? t('fleet.no_data') }}</span>
                <span class="m">{{ stackLine(part) }}</span>
                <span v-if="known && entriesOf(part).length === 1" class="r btns">
                  <button
                    v-for="act in entryActs(known, entriesOf(part)[0] as Entry)"
                    :key="act.id"
                    type="button"
                    class="btn"
                    :data-test="`button-${act.id}`"
                    @click="open = act"
                  >
                    {{ say(act.label) }}
                  </button>
                </span>
              </div>
              <details v-if="part.entries" class="ctrs" :open="isRoot(part, index)">
                <summary>{{ t('ctr.show') }}</summary>
                <template v-for="entry in entriesOf(part)" :key="entry.entry">
                  <div
                    v-if="entriesOf(part).length > 1"
                    class="ctr entry-row"
                    :data-test="`entry-${entry.entry}`"
                  >
                    <span class="n">{{ entry.entry }}</span>
                    <span v-if="known" class="r btns">
                      <button
                        v-for="act in entryActs(known, entry)"
                        :key="act.id"
                        type="button"
                        class="btn"
                        :data-test="`button-${act.id}`"
                        @click="open = act"
                      >
                        {{ say(act.label) }}
                      </button>
                    </span>
                  </div>
                  <p v-if="entry.services === null" class="ctr mu">{{ t('ctr.no_data') }}</p>
                  <div
                    v-for="service in entry.services ?? []"
                    :key="[entry.entry, service.service].join(' ')"
                    class="ctr"
                    :data-test="`container-${entry.entry}-${service.service}`"
                  >
                    <span class="cdot" :class="serviceRing(service)"></span>
                    <span class="n mono">{{ service.service }}</span>
                    <span class="m">{{ serviceState(service) }}</span>
                    <span v-if="known" class="r btns">
                      <button
                        v-for="act in containerActs(known, entry, service)"
                        :key="act.id"
                        type="button"
                        class="btn"
                        :data-test="`button-${act.id}`"
                        @click="open = act"
                      >
                        {{ say(act.label) }}
                      </button>
                    </span>
                  </div>
                </template>
              </details>
            </template>
          </div>
        </section>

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
        </section>
      </div>

      <section v-if="head" class="box">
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
/* the canvas' boards "Сервер — тестовый / боевой": a stack's buttons at its
   right in a column; its containers compact under it -- a dot, a mono name,
   the state, the buttons at the right */
.stack-row {
  align-items: flex-start;
}
.stack-row .m {
  margin-left: auto;
}
.stack-row .r {
  margin-left: 12px;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
}
.ctrs {
  border: none;
  background: none;
  margin: 0;
  padding: 0 16px 12px 44px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ctrs summary {
  color: var(--mu);
  font-size: 12px;
  cursor: pointer;
  list-style: none;
}
.ctrs[open] summary {
  display: none;
}
.ctr {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  flex-wrap: wrap;
}
.ctr .n {
  font-size: 12px;
  color: var(--hi);
}
.ctr .m {
  color: var(--mu);
}
.ctr .r {
  margin-left: auto;
}
.cdot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: 0 0 8px;
  background: var(--mu);
}
.cdot.ok {
  background: var(--ok);
}
.cdot.bad {
  background: var(--err);
}
.entry-row .n {
  font-weight: 600;
}
.ctr .btn,
.stack-row .btn {
  font-size: 12px;
  padding: 3px 10px;
}
</style>
