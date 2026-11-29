<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConfirmBox from '../components/ConfirmBox.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import SchemaForm from '../components/SchemaForm.vue'
import type { FleetServer } from '../fleet'
import type { KeyWait } from '../run'
import {
  argsFrom,
  emptyForm,
  label,
  missing,
  needsName,
  rollsBack,
  type Button,
  type FormValues,
  type RunRow,
} from '../server'
import { useMeStore } from '../stores/me'
import { ago, between, date, dayAndTime, length } from '../when'
import { GROUPS, PLACE, gigabytes, groupOf, ringOf, verbWord, type Group } from '../words'

// A server's card (DM-155): the head (the fleet's row), what stands on it --
// as the box measured it; what is recorded has no source -- its runs, and
// the verbs of the machine the person may queue, as buttons. Each button is
// data of the API: its form, its presets and how it is confirmed -- the
// server's name typed exactly for the destructive, "are you sure?" on prod
// (R-18). Read again every REFRESH_MS while the page is open. Changed by
// DM-221: the canvas' board "Сервер" -- first the news of a machine update
// ("Машина обновлена: X → Y", the owner's first word), the facts, what is
// installed, the actions in the canvas' four groups, the history; every
// internal name through the dictionary (src/words.ts).
const props = defineProps<{ serverId: string }>()
const REFRESH_MS = 30_000

const { t, te, locale } = useI18n()
const { me } = storeToRefs(useMeStore())
const api = useApi()
const head = ref<FleetServer | null>(null)
const runs = ref<RunRow[]>([])
const keyWait = ref<KeyWait | null>(null)
const buttons = ref<Button[]>([])
const missingServer = ref(false)
const error = ref<unknown>(null)
const chosen = ref<Button | null>(null)
const values = ref<FormValues>(emptyForm())
const asked = ref(false)
const pending = ref<{ expected: string | null; args: Record<string, unknown> } | null>(null)
const queued = ref<string | null>(null)
const busy = ref(false)
let timer: ReturnType<typeof setInterval> | undefined

const base = () => apiPath`/api/v1/servers/${props.serverId}`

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
}

// The wait for a key of the server's running run (DM-159); a server not seen
// is the head's to say, as for the buttons.
async function loadKey(): Promise<void> {
  try {
    keyWait.value = await api.get<KeyWait | null>(apiPath`${base()}/key-wait`)
  } catch (failure: unknown) {
    if (!(failure instanceof ApiError && failure.status === 404)) error.value = failure
  }
}

async function loadButtons(): Promise<void> {
  try {
    buttons.value = await api.get<Button[]>(apiPath`${base()}/verbs`)
  } catch (failure: unknown) {
    if (!(failure instanceof ApiError && failure.status === 404)) error.value = failure
  }
}

function choose(button: Button): void {
  chosen.value = button
  values.value = emptyForm()
  asked.value = false
  queued.value = null
  error.value = null
}

async function send(args: Record<string, unknown>, confirmed: boolean): Promise<void> {
  if (!chosen.value) return
  busy.value = true
  pending.value = null
  try {
    await api.post(apiPath`${base()}/commands`, { verb: chosen.value.verb, args, confirmed })
    queued.value = word(chosen.value)
    error.value = null
  } catch (failure: unknown) {
    error.value = failure
  } finally {
    busy.value = false
  }
}

function submit(): void {
  if (!chosen.value || !head.value) return
  let args: Record<string, unknown>
  try {
    args = argsFrom(chosen.value, values.value)
  } catch {
    error.value = new ApiError(0, 'invalid', t('server.bad_json'), null)
    return
  }
  if (missing(chosen.value, args).length > 0) {
    error.value = new ApiError(0, 'invalid', t('server.required'), null)
    return
  }
  if (needsName(chosen.value, args, asked.value)) {
    pending.value = { expected: head.value.name, args }
  } else if (chosen.value.sure || rollsBack(chosen.value, args, head.value.machine_version)) {
    pending.value = { expected: null, args }
  } else {
    void send(args, false)
  }
}

function confirm(): void {
  if (!pending.value || !head.value) return
  const args = { ...pending.value.args }
  if (pending.value.expected !== null) {
    args['confirm'] = pending.value.expected
  }
  void send(args, true)
}

onMounted(() => {
  void load()
  void loadButtons()
  void loadKey()
  timer = setInterval(() => {
    void load()
    void loadKey()
  }, REFRESH_MS)
})
onBeforeUnmount(() => clearInterval(timer))

// The word of a button: the verb's; an unknown verb -- its own label.
function word(button: Button): string {
  const key = `w.verb.${button.verb}.do`
  return te(key) ? t(key) : verbWord(label(button), 'do', t, te)
}

// The canvas' order of the first-hand buttons of a group.
const ORDER = Object.keys(PLACE)

// The buttons in the canvas' groups, first-hand and under "More".
const grouped = computed(() =>
  GROUPS.map((group: Group) => {
    const mine = buttons.value.filter((b) => groupOf(b.verb, b.name === 'always').group === group)
    return {
      group,
      first: mine
        .filter((b) => !groupOf(b.verb, b.name === 'always').more)
        .sort((a, b) => ORDER.indexOf(a.verb) - ORDER.indexOf(b.verb)),
      more: mine.filter((b) => groupOf(b.verb, b.name === 'always').more),
    }
  }).filter((g) => g.first.length + g.more.length > 0),
)

type Look = 'ok' | 'warn' | 'err'
const state = computed((): { look: Look; key: string } => {
  const found = head.value
  if (found === null) return { look: 'warn', key: 'w.state.unknown' }
  if (found.reasons.includes('no-heartbeat')) return { look: 'err', key: 'w.state.offline' }
  if (found.reasons.length > 0) return { look: 'warn', key: 'w.state.attention' }
  if (found.heartbeat_at === null) return { look: 'warn', key: 'w.state.unknown' }
  return { look: 'ok', key: 'w.state.ok' }
})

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

function stackLine(part: NonNullable<FleetServer['stacks']>[number]): string {
  if (part.services === null) return t('fleet.no_data')
  const ill = part.services.filter((s) => s.health === 'unhealthy').length
  const count = t('server.containers', { n: part.services.length })
  return ill === 0
    ? `${count} · ${t('server.healthy')}`
    : `${count} · ${t('server.ill', { n: ill })}`
}

// A release as the canvas shows it: a commit by its 7 first signs, a tag as
// it is (DM-221 fix 2).
function shortRelease(release: string | null): string | null {
  if (release === null) return null
  return /^[0-9a-f]{40}$/.test(release) ? release.slice(0, 7) : release
}

function stackRing(part: NonNullable<FleetServer['stacks']>[number]): string {
  if (part.services === null) return 'half'
  return part.services.some((s) => s.health === 'unhealthy') ? 'bad' : 'ok'
}

// A run's line: the verb's word; a machine update -- "до 0.1.13" when the
// card knows its version.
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
              {{
                head.ssl
                  ? t('server.until', { date: date(head.ssl.expires, locale) })
                  : t('fleet.no_data')
              }}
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
            <div v-for="part in head.stacks" :key="part.stack" class="row">
              <span class="st" :class="stackRing(part)"></span>
              <span class="n">{{ part.stack }}</span>
              <span class="mono mu">{{ shortRelease(part.release) ?? t('fleet.no_data') }}</span>
              <span class="r">{{ stackLine(part) }}</span>
            </div>
          </div>
        </section>

        <section class="box">
          <h2>{{ t('server.actions') }}</h2>
          <p v-if="buttons.length === 0" class="empty" data-test="no-buttons">
            {{ t('server.no_actions') }}
          </p>
          <div data-test="buttons">
            <div v-for="g in grouped" :key="g.group" class="grp" :data-test="`group-${g.group}`">
              <p>{{ t(`w.group.${g.group}`) }}</p>
              <div class="btns">
                <button
                  v-for="button in g.first"
                  :key="label(button)"
                  type="button"
                  class="btn"
                  :class="{ main: button.verb === 'deploy', danger: g.group === 'danger' }"
                  :data-test="`button-${label(button)}`"
                  @click="choose(button)"
                >
                  {{ word(button) }}
                </button>
                <details v-if="g.more.length" class="more">
                  <summary>{{ t('w.group.more') }}</summary>
                  <div class="btns">
                    <button
                      v-for="button in g.more"
                      :key="label(button)"
                      type="button"
                      class="btn"
                      :data-test="`button-${label(button)}`"
                      @click="choose(button)"
                    >
                      {{ word(button) }}
                    </button>
                  </div>
                </details>
              </div>
            </div>
          </div>
          <form v-if="chosen" class="grp" data-test="command" @submit.prevent="submit">
            <p>{{ word(chosen) }}</p>
            <SchemaForm v-model:values="values" :button="chosen" />
            <label v-if="chosen.name === 'ask'" data-test="ask">
              <input v-model="asked" type="checkbox" /> {{ t('server.ask_destructive') }}
            </label>
            <div class="btns">
              <button type="submit" class="btn main" :disabled="busy" data-test="queue">
                {{ t('server.queue') }}
              </button>
              <button type="button" class="btn" @click="chosen = null">
                {{ t('common.cancel') }}
              </button>
            </div>
          </form>
          <ConfirmBox
            v-if="pending"
            :message="pending.expected !== null ? t('server.type_name') : t('server.sure')"
            :expected="pending.expected"
            @confirm="confirm"
            @cancel="pending = null"
          />
          <p v-if="queued" class="grp" data-test="queued">{{ t('server.queued') }} {{ queued }}</p>
        </section>
      </div>

      <section v-if="head" class="box">
        <h2>{{ t('server.runs') }}</h2>
        <p v-if="runs.length === 0" class="empty" data-test="no-runs">{{ t('server.no_runs') }}</p>
        <div data-test="runs">
          <div v-for="run in runs" :key="run.run_id" class="row" :data-test="`run-${run.run_id}`">
            <span class="st" :class="runRing(run)"></span>
            <RouterLink class="n" :to="{ name: 'run', params: { serverId, runId: run.run_id } }">
              {{ runTitle(run) }}
            </RouterLink>
            <span v-if="run.running" class="m" data-test="running">{{ t('server.running') }}</span>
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
  </main>
</template>

<style scoped>
.more {
  border: none;
  padding: 0;
}
.more summary {
  color: var(--ac);
  font-weight: 400;
  font-size: 13px;
  padding: 5px 4px;
}
.more[open] .btns {
  margin-top: 8px;
}
</style>
