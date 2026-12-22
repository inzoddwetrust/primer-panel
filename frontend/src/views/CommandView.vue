<script setup lang="ts">
// The screen right after a button (DM-229, board "Прогон говорит правду"):
// the command waits for the server -- "Ждёт сервер" -- and the page follows
// it by itself: the server takes it, then makes a run of it, and the page
// goes to the run's screen, where the steps come. A refusal or a command the
// server never took is said in words; the code stays in the details.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import { codeText } from '../codes'
import { viaMark } from '../fleet'
import { useMeStore } from '../stores/me'
import { unanswered } from '../restart'
import { verbWord } from '../words'

const props = defineProps<{ serverId: string; commandId: string }>()
const POLL_MS = 2000

interface CommandOut {
  id: string
  verb: string
  state: string
  refusal: string | null
  // DM-241: why, as the machine said it (cli-refusal.v1: its code, its params)
  refusal_reason?: { refused?: string; params?: Record<string, unknown> } | null
  run_id: string | null
  taken_at: string | null
  // DM-249: whose it is, and how it came -- a button, or an AI assistant
  requested_by?: string
  via?: 'panel' | 'mcp'
}

// The time a taken command has to begin its run (PRIMER-PANEL-TZ-2 6; the
// Panel's EXPIRE_AFTER, the envelope's expires_at): after it, expired.
const TAKEN_FOR_MS = 10 * 60 * 1000

const { t, te, locale } = useI18n()
const api = useApi()
const router = useRouter()
const command = ref<CommandOut | null>(null)
const { me } = storeToRefs(useMeStore())
// DM-249: a command an AI assistant gave for a person is marked so
const via = computed(() => {
  const found = command.value
  if (found?.via !== 'mcp') return ''
  return viaMark(found.requested_by === me.value?.user.id ? t('w.by.you') : '', found.via, t)
})
const name = ref<string | null>(null)
const missing = ref(false)
const error = ref<unknown>(null)
// DM-317: the Panel is restarting (its own update) -- said, and asked again
const restarting = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false

const base = () => apiPath`/api/v1/servers/${props.serverId}`

async function poll(): Promise<void> {
  try {
    const found = await api.get<CommandOut>(apiPath`${base()}/commands/${props.commandId}`)
    command.value = found
    error.value = null
    restarting.value = false
    if (found.run_id !== null) {
      await router.replace({
        name: 'run',
        params: { serverId: props.serverId, runId: found.run_id },
      })
      return
    }
    if (found.state !== 'queued' && found.state !== 'taken') return
  } catch (failure: unknown) {
    if (failure instanceof ApiError && failure.status === 404) {
      missing.value = true
      return
    }
    restarting.value = unanswered(failure)
    error.value = restarting.value ? null : failure
  }
  if (!stopped) timer = setTimeout(() => void poll(), POLL_MS)
}

async function loadName(): Promise<void> {
  try {
    name.value = (await api.get<{ name: string }>(base())).name
  } catch {
    // the crumb stands without it
  }
}

onMounted(() => {
  void loadName()
  void poll()
})
onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})

const look = computed(() => {
  const state = command.value?.state
  if (state === 'refused' || state === 'expired') return 'bad'
  return 'wait'
})

// DM-238: a command the server took and began no run of yet has its time --
// minutes from now, said by the clock (changed by DM-241: a time alone, not
// "today at"; the day of a moment ten minutes away needs no word).
const deadline = computed(() => {
  const taken = command.value?.taken_at
  if (command.value?.state !== 'taken' || !taken) return null
  const at = new Date(Date.parse(taken) + TAKEN_FOR_MS)
  return new Intl.DateTimeFormat(locale.value, { hour: '2-digit', minute: '2-digit' }).format(at)
})

// The machine's own reason of a refusal before a run (DM-241), in the
// person's language: `refused/<code>` of its catalog with its parameters.
const reason = computed(() => {
  const given = command.value?.refusal_reason
  if (!given?.refused) return null
  return codeText(locale.value, 'refused/' + given.refused, given.params ?? {})
})

const refusal = computed(() => {
  const code = command.value?.refusal
  if (!code) return null
  return te(`cmd.refused.${code}`) ? t(`cmd.refused.${code}`) : null
})
</script>

<template>
  <main class="wrap command">
    <p v-if="missing" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink>
        /
        <RouterLink :to="{ name: 'server', params: { serverId } }">{{ name ?? '' }}</RouterLink>
        / {{ t('cmd.history') }}
      </div>
      <p v-if="restarting" class="note warn" data-test="restarting">{{ t('restart.note') }}</p>
      <ApiErrorNote v-else-if="error" :error="error" />
      <template v-if="command">
        <div class="head">
          <h1 data-test="command-verb">{{ verbWord(command.verb, 'done', t, te) }}</h1>
          <span class="pill" :class="look === 'bad' ? 'err' : 'warn'" data-test="command-state"
            ><i></i
            >{{ te(`cmd.state.${command.state}`) ? t(`cmd.state.${command.state}`) : '' }}</span
          >
          <span v-if="via" class="mu" data-test="command-via">{{ via }}</span>
        </div>
        <div class="res" :class="look" data-test="command-says">
          <span v-if="look === 'wait'" class="spin" aria-hidden="true"></span>
          <div>
            <template v-if="command.state === 'queued'">
              <b>{{ t('cmd.queued.title') }}</b>
              <span>{{ t('cmd.queued.text') }}</span>
            </template>
            <template v-else-if="command.state === 'taken'">
              <b>{{ t('cmd.taken.title') }}</b>
              <span>{{ t('cmd.taken.text') }}</span>
              <template v-if="deadline">{{ ' ' }}</template
              ><span v-if="deadline" data-test="command-deadline">
                {{ t('cmd.taken.deadline', { at: deadline }) }}</span
              >
            </template>
            <template v-else-if="command.state === 'refused'">
              <b>{{ t('cmd.refused.title') }}</b>
              <span v-if="refusal">{{ refusal }}</span>
              <span v-if="reason" data-test="command-reason">{{ ' ' }}{{ reason }}</span>
            </template>
            <template v-else-if="command.state === 'expired'">
              <b>{{ t('cmd.expired.title') }}</b>
              <span>{{ t('cmd.expired.text') }}</span>
            </template>
          </div>
        </div>
        <details v-if="command.refusal" class="tech">
          <summary>{{ t('config_details') }}</summary>
          <pre class="mono" data-test="command-code">{{ command.refusal }}</pre>
        </details>
        <RouterLink :to="{ name: 'server', params: { serverId } }" data-test="back">{{
          t('cmd.back')
        }}</RouterLink>
      </template>
      <div v-else-if="!error" class="res wait" aria-busy="true">
        <span class="spin" aria-hidden="true"></span>
      </div>
    </template>
  </main>
</template>
