<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConfirmBox from '../components/ConfirmBox.vue'
import KeyWaitNote from '../components/KeyWait.vue'
import { useRuntimeConfig } from '../config-key'
import { useMeStore } from '../stores/me'
import { between, dayAndTime, lengthLong } from '../when'
import { stepKey } from '../words'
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
// machine's codes, the verdict and the log under "Technical details".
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
const pending = ref<{ expected: string | null } | null>(null)
const queued = ref(false)
const keyWait = ref<KeyWait | null>(null)
let stream: StreamSource | undefined

const steps = computed(() => ladder(lines.value))
const log = computed(() => logLines(lines.value, all.value))
const more = computed(() => lines.value.filter((l) => l.event === 'log').length > log.value.length)
const base = () => apiPath`/api/v1/servers/${props.serverId}/runs/${props.runId}`

async function load(): Promise<void> {
  try {
    run.value = await api.get<RunPage>(base())
    status.value = run.value.status
    keyWait.value = run.value.key_wait
  } catch (failure: unknown) {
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
    lines.value = [...lines.value, JSON.parse(event.data) as Line]
  })
  stream.addEventListener('key', (event) => {
    keyWait.value = JSON.parse(event.data) as KeyWait | null
  })
  stream.addEventListener('status', (event) => {
    const next = (JSON.parse(event.data) as { status: string }).status
    status.value = next
    if (next === 'finished' || next === 'abandoned') {
      stream?.close()
      void load()
    }
  })
}

async function copy(): Promise<void> {
  if (run.value?.report_llm != null) {
    await navigator.clipboard.writeText(run.value.report_llm)
  }
}

async function send(confirmed: boolean, name: string | null): Promise<void> {
  const repeat = run.value?.repeat
  if (!repeat) return
  pending.value = null
  const args = name === null ? { ...repeat.args } : { ...repeat.args, confirm: name }
  try {
    await api.post(apiPath`/api/v1/servers/${props.serverId}/commands`, {
      verb: repeat.verb,
      args,
      confirmed,
    })
    queued.value = true
    error.value = null
  } catch (failure: unknown) {
    error.value = failure
  }
}

function again(): void {
  const repeat = run.value?.repeat
  if (!repeat || !run.value) return
  if (repeat.name) {
    pending.value = { expected: run.value.server_name }
  } else if (repeat.sure) {
    pending.value = { expected: null }
  } else {
    void send(false, null)
  }
}

onMounted(async () => {
  await load()
  if (!missing.value) listen()
})
onBeforeUnmount(() => stream?.close())

const title = computed(() => {
  const verb = run.value?.verb
  if (!verb) return t('fleet.no_data')
  const done = te(`w.verb.${verb}.done`) ? t(`w.verb.${verb}.done`) : verb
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
    return by.user_id === me.value?.user.id ? t('w.by.you') : (by.name ?? '')
  return t(`w.by.${by.kind}`)
})

function stepRing(status: string): string {
  if (status === 'ok') return ''
  if (status === 'failed') return 'bad'
  if (status === 'running') return 'run'
  return 'half'
}

function seconds(value: unknown): string {
  return typeof value === 'number' ? lengthLong(value, t, true) : ''
}
</script>

<template>
  <main class="wrap run">
    <p v-if="missing" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink> /
        <RouterLink :to="{ name: 'server', params: { serverId } }">{{
          run?.server_name ?? ''
        }}</RouterLink>
        / {{ t('server.runs') }}
      </div>
      <ApiErrorNote v-if="error" :error="error" />
      <div class="head">
        <h1>{{ title }}</h1>
        <span class="pill" :class="outcome.look === 'run' ? '' : outcome.look" data-test="status"
          ><i></i>{{ pill }}</span
        >
      </div>
      <div v-if="run" class="sum" data-test="summary">
        <div>
          <span>{{ t('run.sum.outcome') }}</span
          ><b>{{ summary }}</b>
        </div>
        <div v-if="who">
          <span>{{ t('run.sum.who') }}</span
          ><b>{{ who }}</b>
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
      <KeyWaitNote v-if="keyWait" :wait="keyWait" />
      <section class="box" :aria-label="t('run.steps')">
        <h2>{{ t('run.happened') }}</h2>
        <p v-if="steps.length === 0" class="empty">{{ t('run.no_steps') }}</p>
        <div v-for="step in steps" :key="step.key" class="step" :data-step="step.name">
          <span class="ic" :class="stepRing(step.status)" aria-hidden="true"></span>
          <div class="t">
            <span class="n">{{ t(stepKey(step.name)) }}</span>
            <span v-if="step.status === 'failed'" class="m">{{ t('run.step_failed') }}</span>
            <span v-else-if="step.status === 'skipped'" class="m">{{ t('run.step_skipped') }}</span>
          </div>
          <span class="r">{{ seconds(step.duration_s) }}</span>
        </div>
      </section>

      <div class="btns">
        <button v-if="run?.repeat" type="button" class="btn" data-test="repeat" @click="again">
          {{ t('run.repeat') }}
        </button>
        <span v-else-if="run" class="mu" data-test="no-repeat">{{
          t('run.repeat_from_card')
        }}</span>
        <button
          v-if="run?.report_llm != null"
          type="button"
          class="btn"
          data-test="copy"
          @click="copy"
        >
          {{ t('run.copy') }}
        </button>
      </div>
      <ConfirmBox
        v-if="pending"
        :message="pending.expected !== null ? t('server.type_name') : t('server.sure')"
        :expected="pending.expected"
        @confirm="send(true, pending?.expected ?? null)"
        @cancel="pending = null"
      />
      <p v-if="queued" class="mu" data-test="queued">
        {{ t('server.queued') }}
        {{
          run?.repeat
            ? te(`w.verb.${run.repeat.verb}.do`)
              ? t(`w.verb.${run.repeat.verb}.do`)
              : run.repeat.verb
            : ''
        }}
      </p>

      <details data-test="technical">
        <summary>{{ t('w.error.details') }}</summary>
        <pre><span data-test="verdict">{{ run?.verb ?? '' }} · run {{ runId }}<template v-if="run?.verdict"> · {{ run.verdict.result }} · exit {{ run.verdict.exit_code }}<template v-if="!run.verdict.verified"> · {{ t('fleet.unverified') }}</template></template></span>
<span v-for="step in steps" :key="step.key" :data-test="`step-${step.name}`">{{ step.phase }}/{{ step.stack }}/{{ step.name }}  <span data-test="step-status">{{ step.status }}</span><template v-if="step.duration_s !== null">  {{ step.duration_s }} s</template><template v-if="step.reason">  {{ JSON.stringify(step.reason) }}</template>
</span></pre>
      </details>

      <details :open="log.length > 0 && outcome.look === 'err'">
        <summary>{{ t('run.log') }}</summary>
        <p v-if="log.length === 0" class="mu" data-test="no-log">{{ t('run.no_log') }}</p>
        <pre
          v-else
          data-test="log"
        ><span v-for="entry in log" :key="String(entry.seq)" :class="String(entry['stream'])">{{ String(entry['at']) }} {{ String(entry['stack']) }}/{{ String(entry['name']) }} {{ String(entry['line']) }}
</span></pre>
        <button v-if="more" type="button" class="btn" data-test="show-all" @click="all = true">
          {{ t('run.show_all') }}
        </button>
      </details>
    </template>
  </main>
</template>

<style scoped>
.stderr {
  color: var(--err);
}
.ic {
  position: relative;
}
.ic::after {
  content: '';
  position: absolute;
  left: 6px;
  top: 3px;
  width: 5px;
  height: 9px;
  border: solid var(--ok);
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}
.ic.bad::after,
.ic.half::after,
.ic.run::after {
  display: none;
}
</style>
