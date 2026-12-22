<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import CopyButton from './CopyButton.vue'
import ModalWindow from './ModalWindow.vue'
import LiveButton from './LiveButton.vue'
import { LINES, LOG_LINES, LOG_SINCE, SINCE, remember, remembered } from '../remembered'
import type { RunPage } from '../run'
import { dayAndTime } from '../when'

// A search in the logs of the server (DM-312, the owner's word 14.12: "to
// read the logs from the Panel") -- the machine's `logs-find`: a pattern, as
// `grep -E` takes it, since when, how many lines at most. Since when and how
// many are the person's, the last they typed in this browser; no number of
// the Panel.
//
// Changed by FIX DM-344 (the approved mock-up): the form stands in the card
// -- what to find, where, "Search" -- and the answer comes into the same
// card: time and the line, then how many were found. "Where" is every stack
// of the server under the name the server gives it, or everywhere; a stack
// chosen is its containers, `<entry>:<service>` (the machine's form). The
// card follows its command and its run itself; the run stays in the history.
const props = defineProps<{
  serverId: string
  // the stacks of the server, each with its containers
  stacks: { stack: string; containers: string[] }[]
}>()
const { t, locale } = useI18n()
const api = useApi()

// a pattern, shown as a hint: a parameter, the texts take no `|` of their own
const EXAMPLE = 'error|timeout'
const EVERYWHERE = ''
const POLL_MS = 2000
const text = ref('')
const where = ref(EVERYWHERE)
const since = ref(remembered(LOG_SINCE))
const lines = ref(remembered(LOG_LINES))
const error = ref<unknown>(null)

interface Found {
  text: string
  since: string
  rows: { when: string; where: string; line: string }[]
  missing: string[]
  truncated: boolean
}
const going = ref(false)
const found = ref<Found | null>(null)
// The owner's word 22.12: what was found is long lines -- they open in a wide
// window, not in the narrow card of the form; the card keeps the count and
// the way back to the window.
const shown = ref(false)
const foundText = computed(() =>
  (found.value?.rows ?? []).map((row) => [row.when, row.where, row.line].join(' ')).join('\n'),
)
const failed = ref<string | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false
onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})

const ready = computed(
  () =>
    text.value.trim() !== '' &&
    new RegExp(SINCE).test(since.value) &&
    new RegExp(LINES).test(lines.value),
)
const base = () => apiPath`/api/v1/servers/${props.serverId}`
const pause = () => new Promise<void>((done) => (timer = setTimeout(done, POLL_MS)))

function whenOf(moment: string): string {
  return Number.isNaN(Date.parse(moment))
    ? moment
    : dayAndTime(moment, t, locale.value, new Date(), true)
}

function answerOf(page: RunPage, asked: { text: string; since: string }): Found | null {
  const fact = (page.findings?.steps ?? []).find((step) => step.name === 'logs_find')?.verify
  if (!fact) return null
  const rows = Array.isArray(fact['lines']) ? (fact['lines'] as Record<string, unknown>[]) : []
  return {
    ...asked,
    rows: rows.map((row) => ({
      when: whenOf(String(row['time'] ?? '')),
      where: [row['stack'], row['service']].filter(Boolean).map(String).join(':'),
      line: String(row['line'] ?? ''),
    })),
    missing: Array.isArray(fact['missing']) ? (fact['missing'] as unknown[]).map(String) : [],
    truncated: fact['truncated'] === true,
  }
}

// One command, then its run, then the run's answer: asked again every
// POLL_MS until the run has its verdict.
async function search(): Promise<boolean | null> {
  if (going.value) return null // a second press: the first goes
  error.value = null
  failed.value = null
  found.value = null
  going.value = true
  remember(LOG_SINCE, since.value)
  remember(LOG_LINES, lines.value)
  const asked = { text: text.value, since: since.value }
  const containers = props.stacks.find((s) => s.stack === where.value)?.containers ?? []
  try {
    const made = await api.post<{ id: string }>(apiPath`${base()}/commands`, {
      verb: 'logs-find',
      args: {
        pattern: text.value,
        since: since.value,
        lines: lines.value,
        ...(containers.length ? { containers } : {}),
      },
      confirmed: true,
    })
    let run: string | null = null
    while (!stopped && run === null) {
      const command = await api.get<{ state: string; run_id: string | null }>(
        apiPath`${base()}/commands/${made.id}`,
      )
      run = command.run_id
      if (run === null && command.state !== 'queued' && command.state !== 'taken') {
        failed.value = t('logs.search.refused')
        return false
      }
      if (run === null) await pause()
    }
    while (!stopped && run !== null) {
      const page = await api.get<RunPage>(apiPath`${base()}/runs/${run}`)
      if (page.verdict !== null || page.status !== 'running') {
        found.value = answerOf(page, asked)
        shown.value = found.value !== null && found.value.rows.length > 0
        if (found.value === null) failed.value = t('logs.search.no_answer')
        return found.value !== null
      }
      await pause()
    }
    return null
  } catch (failure: unknown) {
    error.value = failure
    return false
  } finally {
    going.value = false
  }
}
</script>

<template>
  <section class="box" data-test="log-search">
    <h2>{{ t('logs.search.title') }}</h2>
    <form class="frow" data-test="log-form" @submit.prevent>
      <label
        >{{ t('logs.search.text') }}
        <input
          v-model="text"
          type="text"
          autocomplete="off"
          spellcheck="false"
          :placeholder="EXAMPLE"
          data-test="log-text"
        />
      </label>
      <label class="short"
        >{{ t('logs.search.where') }}
        <select v-model="where" data-test="log-where">
          <option :value="EVERYWHERE">{{ t('logs.search.everywhere') }}</option>
          <option v-for="s in stacks" :key="s.stack" :value="s.stack">{{ s.stack }}</option>
        </select>
      </label>
      <label class="short"
        >{{ t('logs.search.since') }}
        <input
          v-model="since"
          type="text"
          :placeholder="t('logs.search.since_hint')"
          data-test="log-since"
        />
      </label>
      <label class="short"
        >{{ t('logs.search.lines') }}
        <input
          v-model="lines"
          type="text"
          inputmode="numeric"
          :placeholder="t('logs.search.lines_hint')"
          data-test="log-lines"
        />
      </label>
      <LiveButton look="main" :act="search" :disabled="!ready" test-id="log-go" submit>
        {{ t('logs.search.go') }}
      </LiveButton>
    </form>
    <p v-if="going" class="txt" data-test="log-going">
      <span class="spin small"></span> {{ t('logs.search.going') }}
    </p>
    <ApiErrorNote v-if="error" :error="error" />
    <p v-if="failed" class="say-bad" data-test="log-failed">{{ failed }}</p>
    <template v-if="found">
      <span class="txt" data-test="log-count">{{
        found.rows.length
          ? t('logs.search.count', { n: found.rows.length, since: found.since })
          : t('logs.found.none', { text: found.text })
      }}</span>
      <span v-if="found.truncated" class="txt" data-test="log-more">{{
        t('logs.found.more', { n: found.rows.length })
      }}</span>
      <span v-if="found.missing.length" class="txt" data-test="log-missing">{{
        t('logs.found.missing', { list: found.missing.join(', ') })
      }}</span>
      <button
        v-if="found.rows.length"
        type="button"
        class="btn"
        data-test="log-open"
        @click="shown = true"
      >
        {{ t('logs.search.open') }}
      </button>
      <ModalWindow
        v-if="shown && found.rows.length"
        wide
        :title="t('logs.found.title', { text: found.text })"
        test-id="log-window"
        @close="shown = false"
      >
        <div class="mb">
          <p class="found-head">
            <span class="mu">{{
              t('logs.search.count', { n: found.rows.length, since: found.since })
            }}</span>
            <CopyButton :text="foundText" :label="t('logs.search.copy')" test-id="log-copy" />
          </p>
          <div class="found" data-test="log-found">
            <div v-for="(row, i) in found.rows" :key="i" class="frow-log" data-test="log-row">
              <span class="wh">{{ row.when }}</span>
              <span class="wr">{{ row.where }}</span>
              <span class="ln">{{ row.line }}</span>
            </div>
          </div>
        </div>
        <div class="mf">
          <button type="button" class="btn" data-test="log-close" @click="shown = false">
            {{ t('common.close') }}
          </button>
        </div>
      </ModalWindow>
    </template>
  </section>
</template>
