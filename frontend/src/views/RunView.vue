<script setup lang="ts">
import CopyButton from '../components/CopyButton.vue'
import { storeToRefs } from 'pinia'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import type { Act, Text } from '../actions'
import { codeText, paramsOf } from '../codes'
import { doctorRows, factsText, outcomeOf } from '../outcome'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ActionDialog from '../components/ActionDialog.vue'
import LiveButton from '../components/LiveButton.vue'
import RunAnswer from '../components/RunAnswer.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import { useRuntimeConfig } from '../config-key'
import { unanswered } from '../restart'
import { useMeStore } from '../stores/me'
import { viaMark } from '../fleet'
import { between, dayAndTime, lengthLong } from '../when'
import { sizeOf, stepWord, verbWord } from '../words'
import {
  ladder,
  logLines,
  useStream,
  type KeyWait,
  type Line,
  type RunPage,
  type StreamSource,
} from '../run'

// A run (DM-156): its ladder of steps live, its log, its verdict, "repeat"
// and "copy for an LLM". The lines come by the stream as the box sends them;
// the state, the report and what "repeat" queues are the API's. Changed by
// DM-221: the canvas' board "Прогон" -- the outcome, who, when, how long; a
// phrase of the dictionary for every step (no fact in it, DM-221 В6); the
// machine's codes, the verdict and the log under "Technical details". A
// line of the log is never red by its stream: the machine marks no line an
// error, and a tool writes its usual words to stderr (DM-221 fix 2).
// Changed by DM-229 (board "Прогон говорит правду"): the outcome in words by
// the facts of the steps (src/outcome.ts) over the summary; the steps of a
// check in the ladder from its report; the facts in the details and in the
// report copied; "repeat" through the window of an action, then the
// command's screen.
const props = defineProps<{ serverId: string; runId: string }>()
const { t, te, locale } = useI18n()
const { me } = storeToRefs(useMeStore())
const api = useApi()
const open = useStream()
const config = useRuntimeConfig()
const run = ref<RunPage | null>(null)
const lines = ref<Line[]>([])
const status = ref<string | null>(null)
const missing = ref(false)
const error = ref<unknown>(null)
const all = ref(false)
const repeating = ref<Act | null>(null)
const product = ref('')
const router = useRouter()
const keyWait = ref<KeyWait | null>(null)
let stream: StreamSource | undefined
// DM-317: the Panel restarts in the middle of a run of its own update (its
// server is a server of the Panel). An EventSource that nginx answered 502 or
// 504 is closed for good: the page opens a new one after a pause that grows
// to RETRY_MAX_MS, says why meanwhile (`restarting`), and drops the lines the
// new stream sends again -- every line comes from its first, by its seq.
const RETRY_FIRST_MS = 2000
const RETRY_MAX_MS = 30000
const restarting = ref(false)
let lastSeq = 0
let retry: ReturnType<typeof setTimeout> | undefined
let pause = RETRY_FIRST_MS
let over = false

// DM-291 fix: a warning in the machine's words -- its code by the catalog
// with its parameters; the package (slot) named beside it
function warningWords(item: Record<string, unknown>): string {
  const code = typeof item['code'] === 'string' ? item['code'] : ''
  const words = codeText(locale.value, code, paramsOf(item)) ?? code
  const slot = typeof item['slot'] === 'string' ? item['slot'] : null
  return slot ? `${words} · ${t('run.warning_package', { slot })}` : words
}

const steps = computed(() => ladder(lines.value))
// DM-252 (the machine's DM-250): how many steps the main phase has, as its
// started steps say it; none -- a machine before it
const planTotal = computed(() => {
  for (const line of [...lines.value].reverse()) {
    const total = (line as Record<string, unknown>)['total']
    if (
      (line as Record<string, unknown>)['event'] === 'step_started' &&
      typeof total === 'number'
    ) {
      return total
    }
  }
  return null
})
const doneCount = computed(
  () =>
    lines.value.filter((line) => (line as Record<string, unknown>)['event'] === 'step_finished')
      .length,
)
// the step whose facts are open (DM-246, G5)
const opened = ref<string | null>(null)
const log = computed(() => logLines(lines.value, all.value))
// The owner's word 22.12: on the page the newest line is the first -- what
// goes on is seen without scrolling to the end; the copy of the journal is
// in the order the lines came.
const logShown = computed(() => [...log.value].reverse())
function logRow(entry: Line): string {
  const of = entry as Record<string, unknown>
  return [of['at'], [of['stack'], of['name']].map(String).join('/'), of['line']]
    .map(String)
    .join(' ')
}
const logText = computed(() => log.value.map(logRow).join('\n') + '\n')
// The run is over: the last row of "What happened" says so, by another mark
// than a step's (the owner's word 22.12).
const ended = computed(() => status.value === 'finished' || status.value === 'abandoned')
const more = computed(() => lines.value.filter((l) => l.event === 'log').length > log.value.length)
const base = () => apiPath`/api/v1/servers/${props.serverId}/runs/${props.runId}`

async function load(): Promise<void> {
  try {
    run.value = await api.get<RunPage>(base())
    status.value = run.value.status
    keyWait.value = run.value.key_wait
    error.value = null
  } catch (failure: unknown) {
    if (restarting.value && unanswered(failure)) return // the note says it
    if (failure instanceof ApiError && failure.status === 404) {
      missing.value = true
      return
    }
    error.value = failure
  }
}

function listen(): void {
  let path: string
  try {
    path = String(apiPath`/api/v1/streams/servers/${props.serverId}/runs/${props.runId}`)
  } catch (failure: unknown) {
    error.value = failure // no stream of an address that is not of its form
    return
  }
  stream = open(config.apiOrigin + path)
  stream.addEventListener('line', (event) => {
    restarting.value = false
    pause = RETRY_FIRST_MS
    const line = JSON.parse(event.data) as Line
    if (typeof line.seq === 'number') {
      if (line.seq <= lastSeq) return // sent again by a new stream
      lastSeq = line.seq
    }
    lines.value = [...lines.value, line]
  })
  stream.addEventListener('error', () => {
    if (over) return
    restarting.value = true
    stream?.close()
    clearTimeout(retry)
    retry = setTimeout(() => {
      if (over) return
      void load()
      listen()
    }, pause)
    pause = Math.min(pause * 2, RETRY_MAX_MS)
  })
  stream.addEventListener('key', (event) => {
    keyWait.value = JSON.parse(event.data) as KeyWait | null
  })
  stream.addEventListener('status', (event) => {
    const next = (JSON.parse(event.data) as { status: string }).status
    status.value = next
    restarting.value = false
    if (next === 'finished' || next === 'abandoned') {
      over = true
      stream?.close()
      void load().then(showWhy)
    }
  })
}

// DM-377: a run that ends red while the person looks at it -- why, at the top
// of the page, is brought to their eyes.
const page = ref<HTMLElement | null>(null)
async function showWhy(): Promise<void> {
  const result = run.value?.verdict?.result
  if (result !== 'red' && status.value !== 'abandoned') return
  await nextTick()
  const why =
    page.value?.querySelector<HTMLElement>('[data-test="outcome"]') ??
    page.value?.querySelector<HTMLElement>('[data-test="summary"]')
  why?.scrollIntoView?.({ block: 'center' })
  why?.focus({ preventScroll: true })
}

// DM-312: "Stop the run" -- a run that runs (the owner's word 14.12: no
// limit by default, a person stops a run that hangs); asked twice, then
// `stop-run` of this run: the run ends red by itself and the page says it.
const asking = ref(false)
const stopAsked = ref(false)
const stopError = ref<unknown>(null)
const runs = computed(() => status.value === 'running' || status.value === 'silent')
const stoppable = computed(() => run.value?.can_stop === true && runs.value && !stopAsked.value)

async function stopRun(): Promise<boolean> {
  stopError.value = null
  try {
    await api.post(apiPath`/api/v1/servers/${props.serverId}/commands`, {
      verb: 'stop-run',
      args: { run_id: props.runId },
      confirmed: true,
    })
    stopAsked.value = true
    asking.value = false
    return true
  } catch (failure: unknown) {
    stopError.value = failure
    return false
  }
}

// DM-377: "Check the key" of a run that waits: `key-look` reaches it, it looks
// at once, and its answer comes by the stream -- the wait changes. The command
// itself is asked after beside it: one the machine refused (the run waits for
// no key now) is said in the machine's words. The first of the two is the
// answer; none in LOOK_MS -- said so, the button free to be pressed again.
const LOOK_MS = 15000
const ASK_MS = 1000

interface Pressed {
  state: string
  refusal: string | null
  refusal_reason?: { refused?: string; params?: Record<string, unknown> } | null
}
function refusedWords(command: Pressed): string {
  const why = command.refusal_reason
  const words = why?.refused
    ? codeText(locale.value, 'refused/' + why.refused, why.params ?? {})
    : null
  if (words) return words
  const own = `cmd.refused.${command.refusal}`
  return te(own) ? t(own) : t('key.unanswered')
}
const keyLook = computed(() =>
  run.value?.can_key_look === true && keyWait.value?.wait_s === null && runs.value
    ? checkKey
    : undefined,
)

async function checkKey(): Promise<boolean | string> {
  const before = keyWait.value
  let done: (ok: boolean | string) => void = () => {}
  const answered = new Promise<boolean | string>((resolve) => (done = resolve))
  let asked: ReturnType<typeof setTimeout> | undefined
  let settled = false
  const stop = watch(keyWait, (now) => {
    const same = now?.at === before?.at && now?.state === before?.state
    if (!same || now?.attempt?.attempt !== before?.attempt?.attempt)
      done(now?.attempt?.result === 'access' || now?.state === 'granted')
  })
  const late = setTimeout(() => done(t('key.unanswered')), LOOK_MS)
  try {
    const made = await api.post<{ id: string }>(
      apiPath`/api/v1/servers/${props.serverId}/commands`,
      {
        verb: 'key-look',
        args: { run_id: props.runId },
        confirmed: true,
      },
    )
    const ask = async (): Promise<void> => {
      try {
        const now = await api.get<Pressed>(
          apiPath`/api/v1/servers/${props.serverId}/commands/${made.id}`,
        )
        if (now.state === 'refused' || now.state === 'expired') done(refusedWords(now))
      } catch {
        // the stream may still answer; none -- LOOK_MS says so
      }
      if (!settled) asked = setTimeout(() => void ask(), ASK_MS)
    }
    asked = setTimeout(() => void ask(), ASK_MS)
    return await answered
  } finally {
    settled = true
    stop()
    clearTimeout(late)
    clearTimeout(asked)
  }
}

// DM-312: the same button on a run that is over, red without access -- a
// machine before v0.1.34, or a run nobody started (changed by DM-377): the
// keys are looked at (`key-check`), and once they work the Panel runs this
// run's command again (`repeat_run`).
const keyError = ref<unknown>(null)
const keyCheckable = computed(
  () =>
    run.value?.can_key_check === true &&
    keyWait.value?.state === 'not_granted' &&
    (keyWait.value.reason ?? '').endsWith('no-access'),
)

async function keyAdded(): Promise<boolean> {
  keyError.value = null
  try {
    const made = await api.post<{ id: string }>(
      apiPath`/api/v1/servers/${props.serverId}/commands`,
      { verb: 'key-check', args: {}, confirmed: true, repeat_run: props.runId },
    )
    await router.push({ name: 'command', params: { serverId: props.serverId, commandId: made.id } })
    return true
  } catch (failure: unknown) {
    keyError.value = failure
    return false
  }
}

// "Repeat": the run's verb and arguments again, through the window of an
// action -- a destructive one asks the tick, and the Panel puts the name.
const repeatAct = computed((): Act | null => {
  const repeat = run.value?.repeat
  if (!repeat || !run.value) return null
  const name = run.value.server_name
  const args = repeat.name ? { ...repeat.args, confirm: name } : { ...repeat.args }
  const verb = verbWord(repeat.verb, 'do', t, te)
  return {
    id: 'repeat',
    verb: repeat.verb,
    main: false,
    label: { key: 'run.repeat' },
    why: null,
    off: null,
    tag: null,
    dialog: {
      title: { key: 'act.dialog.repeat.title', params: { verb } },
      lines: [{ key: 'act.dialog.repeat.what' }],
      choice: null,
      many: false,
      field: null,
      chosen: null,
      warn: null,
      dangerous: repeat.name,
      confirm: () => ({ key: 'act.dialog.repeat.confirm' }),
      args: () => args,
    },
  }
})

async function queue(verb: string, all: Record<string, unknown>[]): Promise<void> {
  const made = await api.post<{ id: string }>(apiPath`/api/v1/servers/${props.serverId}/commands`, {
    verb,
    args: all[0],
    confirmed: true,
  })
  repeating.value = null
  await router.push({ name: 'command', params: { serverId: props.serverId, commandId: made.id } })
}

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

const found = computed(() =>
  outcomeOf(
    run.value?.verb ?? null,
    run.value?.verdict?.result ?? null,
    run.value?.findings ?? null,
    {
      product: product.value,
      when: (moment: string) => dayAndTime(moment, t, locale.value, new Date(), true),
      size: (bytes: number) => sizeOf(bytes, t, locale.value),
      step: (name: string) => stepWord(name, locale.value),
      code: (code: string, params: Record<string, unknown>) => codeText(locale.value, code, params),
    },
  ),
)

// The verdict's steps, when the journal brought none (a run the history
// brought, without its lines): the ladder of the facts, not "no steps yet".
const factSteps = computed(() =>
  steps.value.length === 0 ? (run.value?.findings?.steps ?? []) : [],
)

const checks = computed(() =>
  run.value?.verb === 'doctor'
    ? doctorRows(run.value.findings ?? null, (code, params) => codeText(locale.value, code, params))
    : [],
)
const checkedClean = computed(
  () =>
    run.value?.verb === 'doctor' &&
    run.value.findings?.doctor_diff?.length === 0 &&
    run.value.verdict?.result === 'green',
)

// The report copied for an LLM: the box's, then the facts of its steps.
const report = computed(() => {
  const llm = run.value?.report_llm ?? ''
  const facts = factsText(run.value?.findings ?? null)
  return facts ? `${llm}\n\n## ${t('outcome.facts')}\n${facts}\n` : llm
})

// The product's name, for the outcome's words.
async function loadProduct(): Promise<void> {
  try {
    const head = await api.get<{ project: { name: string } }>(
      apiPath`/api/v1/servers/${props.serverId}`,
    )
    product.value = head.project.name
  } catch {
    // the outcome stands without it
  }
}

onMounted(async () => {
  await load()
  if (run.value) void loadProduct()
  if (!missing.value) listen()
})
onBeforeUnmount(() => {
  over = true
  clearTimeout(retry)
  stream?.close()
})

const title = computed(() => {
  const verb = run.value?.verb
  if (!verb) return t('fleet.no_data')
  const done = verbWord(verb, 'done', t, te)
  const to = run.value?.machine_update?.to
  return to ? t('run.done_to', { done, to }) : done
})

type Look = 'ok' | 'warn' | 'err' | 'run'
const outcome = computed((): { look: Look; key: string } => {
  const result = run.value?.verdict?.result
  if (result === 'green') return { look: 'ok', key: 'run.outcome.green' }
  if (result === 'red') return { look: 'err', key: 'run.outcome.red' }
  if (result === 'incomplete') return { look: 'warn', key: 'run.outcome.incomplete' }
  if (status.value === 'abandoned') return { look: 'err', key: 'run.outcome.abandoned' }
  if (status.value === 'silent') return { look: 'warn', key: 'run.outcome.silent' }
  return { look: 'run', key: 'run.outcome.running' }
})

// The word of the head's pill: the outcome once the run is over, the state
// while it runs or when it broke off.
const pill = computed(() => {
  const result = run.value?.verdict?.result
  if (status.value === 'finished' && result && te(`run.pill.${result}`)) {
    return t(`run.pill.${result}`)
  }
  return status.value ? t(`run.status.${status.value}`) : t('common.loading')
})

const summary = computed(() => {
  const update = run.value?.machine_update
  if (update?.to && run.value?.verdict?.result === 'green') {
    // the same version before and after: nothing changed (DM-221 fix 2)
    if (update.from === update.to) return t('server.news.stood', { to: update.to })
    return update.from
      ? t('server.news.updated_from', { from: update.from, to: update.to })
      : t('server.news.updated_to', { to: update.to })
  }
  return t(outcome.value.key)
})

const who = computed(() => {
  const by = run.value?.started_by
  if (!by) return ''
  if (by.kind === 'person')
    return viaMark(by.user_id === me.value?.user.id ? t('w.by.you') : (by.name ?? ''), by.via, t)
  return t(`w.by.${by.kind}`)
})

function stepRing(status: string): string {
  if (status === 'ok') return ''
  if (status === 'failed') return 'bad'
  if (status === 'running') return 'run'
  return 'half'
}

// A length in the technical details: to the hundredth (DM-221 fix 2).
function hundredths(value: unknown): string {
  return typeof value === 'number' ? String(Math.round(value * 100) / 100) : String(value)
}

function seconds(value: unknown): string {
  return typeof value === 'number' ? lengthLong(value, t, true) : ''
}
</script>

<template>
  <main ref="page" class="wrap run">
    <p v-if="missing" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink> /
        <RouterLink :to="{ name: 'server', params: { serverId } }">{{
          run?.server_name ?? ''
        }}</RouterLink>
        / {{ t('server.runs') }}
      </div>
      <p v-if="restarting" class="note warn" data-test="restarting">{{ t('restart.note') }}</p>
      <ApiErrorNote v-else-if="error" :error="error" />
      <div class="head">
        <h1>{{ title }}</h1>
        <span class="pill" :class="outcome.look === 'run' ? '' : outcome.look" data-test="status"
          ><i></i>{{ pill }}</span
        >
      </div>
      <div v-if="found" class="res" :class="found.look" tabindex="-1" data-test="outcome">
        <span class="st" :class="found.look" aria-hidden="true"></span>
        <div>
          <b data-test="outcome-title">{{ say(found.title) }}</b>
          <span data-test="outcome-text">{{ say(found.text) }}</span>
          <template v-if="found.link">
            {{ ' ' }}
            <RouterLink
              :to="{ name: found.link.to, params: { serverId } }"
              data-test="outcome-link"
              >{{ say(found.link.text) }}</RouterLink
            >
          </template>
        </div>
      </div>
      <!-- DM-291 fix: the warnings of the verdict, at once under its outcome
           (the owner's law: an error in sight) -->
      <section
        v-if="run?.findings?.warnings?.length"
        class="res warn warnings"
        data-test="warnings"
      >
        <b>{{ t('run.warnings', { n: run.findings.warnings.length }) }}</b>
        <ul>
          <li v-for="(item, i) in run.findings.warnings" :key="i" data-test="warning">
            {{ warningWords(item) }}
          </li>
        </ul>
      </section>
      <div v-if="run" class="sum" tabindex="-1" data-test="summary">
        <div>
          <span>{{ t('run.sum.outcome') }}</span
          ><b>{{ summary }}</b>
        </div>
        <div v-if="who">
          <span>{{ t('run.sum.who') }}</span
          ><b data-test="who">{{ who }}</b>
        </div>
        <div>
          <span>{{ t('run.sum.start') }}</span
          ><b>{{ dayAndTime(run.started_at, t, locale, new Date(), true) }}</b>
        </div>
        <div v-if="between(run.started_at, run.ended_at) !== null">
          <span>{{ t('run.sum.took') }}</span
          ><b>{{ lengthLong(between(run.started_at, run.ended_at), t) }}</b>
        </div>
      </div>
      <KeyWaitNote v-if="keyWait" :wait="keyWait" :check="keyLook" focus />
      <!-- DM-312: the key added -- looked at now, the run again once it works -->
      <section v-if="keyCheckable" class="hint-note warn" data-test="key-added">
        <div>
          <b>{{ t('key.added.title') }}</b>
          <span class="mu">{{ t('key.added.text') }}</span>
          <div class="line">
            <LiveButton look="main" :act="keyAdded" test-id="key-added-go">{{
              t('key.added.go')
            }}</LiveButton>
          </div>
          <ApiErrorNote v-if="keyError" :error="keyError" />
        </div>
      </section>
      <!-- DM-312: a run that runs, stopped by a person -->
      <section v-if="stoppable || (stopAsked && runs)" class="hint-note" data-test="stop-run">
        <div>
          <template v-if="stopAsked">
            <b data-test="stop-asked">{{ t('run.stop.asked') }}</b>
          </template>
          <template v-else-if="asking">
            <b>{{ t('run.stop.sure') }}</b>
            <div class="line">
              <LiveButton look="danger" :act="stopRun" test-id="stop-go">{{
                t('run.stop.go')
              }}</LiveButton>
              <button type="button" class="btn" data-test="stop-cancel" @click="asking = false">
                {{ t('run.stop.cancel') }}
              </button>
            </div>
          </template>
          <button v-else type="button" class="btn" data-test="stop-ask" @click="asking = true">
            {{ t('run.stop.ask') }}
          </button>
          <ApiErrorNote v-if="stopError" :error="stopError" />
        </div>
      </section>
      <RunAnswer v-if="run?.findings" :steps="run.findings.steps" />
      <section class="box" :aria-label="t('run.steps')">
        <h2>
          {{ t('run.happened') }}
          <span v-if="planTotal !== null" class="r mu" data-test="plan-count">{{
            t('run.plan_count', { total: planTotal, done: doneCount })
          }}</span>
        </h2>
        <p v-if="checkedClean && steps.length === 0" class="empty" data-test="checks-clean">
          {{ t('outcome.doctor_all') }}
        </p>
        <p v-else-if="steps.length + checks.length + factSteps.length === 0" class="empty">
          {{ t('run.no_steps') }}
        </p>
        <!-- changed by DM-246 (G5, the board "Установка"): a step opens its facts -->
        <div v-for="step in steps" :key="step.key" class="step-wrap">
          <button
            type="button"
            class="step"
            :data-step="step.name"
            :aria-expanded="opened === step.key"
            @click="opened = opened === step.key ? null : step.key"
          >
            <span class="ic" :class="stepRing(step.status)" aria-hidden="true"></span>
            <span class="t">
              <span class="n">{{ stepWord(step.name, locale) }}</span>
              <span v-if="step.status === 'failed'" class="m">{{ t('run.step_failed') }}</span>
              <span v-else-if="step.status === 'skipped'" class="m">{{
                t('run.step_skipped')
              }}</span>
            </span>
            <span class="r">{{ seconds(step.duration_s) }}</span>
          </button>
          <dl v-if="opened === step.key" class="facts-of" :data-test="`facts-${step.name}`">
            <dt>{{ t('run.step_stack') }}</dt>
            <dd>{{ step.stack }}</dd>
            <template v-for="(value, name) in step.verify ?? {}" :key="String(name)">
              <dt>{{ name }}</dt>
              <dd>{{ typeof value === 'string' ? value : JSON.stringify(value) }}</dd>
            </template>
            <template v-if="step.reason">
              <dt>{{ t('run.step_reason') }}</dt>
              <dd>{{ JSON.stringify(step.reason) }}</dd>
            </template>
          </dl>
        </div>
        <div
          v-for="step in factSteps"
          :key="['v', step.phase, step.stack, step.name].join(' ')"
          class="step"
          :data-step="step.name"
          data-test="fact-step"
        >
          <span class="ic" :class="stepRing(step.status)" aria-hidden="true"></span>
          <div class="t">
            <span class="n">{{ stepWord(step.name, locale) }}</span>
            <span v-if="step.status === 'failed'" class="m">{{ t('run.step_failed') }}</span>
            <span v-else-if="step.status === 'skipped'" class="m">{{ t('run.step_skipped') }}</span>
          </div>
        </div>
        <div
          v-for="check in checks"
          :key="[check.stack, check.name, check.code].join(' ')"
          class="step"
          :data-step="check.name"
          data-test="check"
        >
          <span class="ic half" aria-hidden="true"></span>
          <div class="t">
            <span class="n">{{ stepWord(check.name, locale) }}</span>
            <span class="m" data-test="check-words">{{
              t('outcome.finding', {
                stack: check.stack,
                words: check.words ?? t('outcome.diff_step'),
              })
            }}</span>
          </div>
        </div>
        <div
          v-if="ended && steps.length + checks.length + factSteps.length > 0"
          class="step end"
          data-test="run-end"
        >
          <span class="ic end" :class="outcome.look" aria-hidden="true">
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.5"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M6 21V4h12l-3 4.5 3 4.5H6"></path>
            </svg>
          </span>
          <div class="t">
            <span class="n">{{
              outcome.look === 'ok' ? t('run.end.done') : t('run.end.over')
            }}</span>
            <span v-if="outcome.look !== 'ok'" class="m">{{ t(outcome.key) }}</span>
          </div>
        </div>
      </section>

      <div class="btns">
        <button
          v-if="repeatAct"
          type="button"
          class="btn"
          data-test="repeat"
          @click="repeating = repeatAct"
        >
          {{ t('run.repeat') }}
        </button>
        <span v-else-if="run" class="mu" data-test="no-repeat">{{
          t('run.repeat_from_card')
        }}</span>
        <CopyButton
          v-if="run?.report_llm != null"
          :text="report"
          :label="t('run.copy')"
          test-id="copy"
        />
      </div>
      <ActionDialog v-if="repeating" :act="repeating" :queue="queue" @close="repeating = null" />

      <details data-test="technical">
        <summary>{{ t('w.error.details') }}</summary>
        <pre><span data-test="verdict">{{ run?.verb ?? '' }} · run {{ runId }}<template v-if="run?.verdict"> · {{ run.verdict.result }} · exit {{ run.verdict.exit_code }}<template v-if="!run.verdict.verified"> · {{ t('fleet.unverified') }}</template></template></span>
<span v-for="step in steps" :key="step.key" :data-test="`step-${step.name}`">{{ step.phase }}/{{ step.stack }}/{{ step.name }}  <span data-test="step-status">{{ step.status }}</span><template v-if="step.duration_s !== null">  {{ hundredths(step.duration_s) }} s</template><template v-if="step.reason">  {{ JSON.stringify(step.reason) }}</template><template v-if="step.verify">  {{ JSON.stringify(step.verify) }}</template>
</span><span v-for="check in checks" :key="['d', check.stack, check.name, check.code].join(' ')" data-test="check-code">doctor_diff {{ check.stack }}/{{ check.name }}  {{ check.code }}
</span><template v-if="run?.findings && steps.length === 0"><span v-for="step in run.findings.steps" :key="['f', step.phase, step.stack, step.name].join(' ')" data-test="fact">{{ step.phase }}/{{ step.stack }}/{{ step.name }}  {{ step.status }}<template v-if="step.verify">  {{ JSON.stringify(step.verify) }}</template>
</span></template></pre>
      </details>

      <details :open="log.length > 0 && outcome.look === 'err'">
        <summary>{{ t('run.log') }}</summary>
        <p v-if="log.length === 0" class="mu" data-test="no-log">{{ t('run.no_log') }}</p>
        <template v-else>
          <p class="log-head">
            <span class="mu" data-test="log-order">{{ t('run.log_order') }}</span>
            <CopyButton :text="logText" :label="t('run.copy_log')" test-id="copy-log" />
          </p>
          <pre
            data-test="log"
          ><span v-for="entry in logShown" :key="String(entry.seq)">{{ logRow(entry) }}
</span></pre>
        </template>
        <button v-if="more" type="button" class="btn" data-test="show-all" @click="all = true">
          {{ t('run.show_all') }}
        </button>
      </details>
    </template>
  </main>
</template>

<style scoped>
.log-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin: 0 0 8px;
  font-size: 12px;
}
.step-wrap .step {
  width: 100%;
  background: none;
  border: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.facts-of {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 2px 12px;
  margin: 0 0 8px 28px;
  font-size: 12px;
  overflow-x: auto;
}
.facts-of dt {
  color: var(--mu);
}
.facts-of dd {
  margin: 0;
  word-break: break-word;
}
.warnings {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}
.warnings ul {
  margin: 0;
  padding-left: 18px;
}
</style>
