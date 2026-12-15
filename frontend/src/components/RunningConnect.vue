<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import ConnectBox from './ConnectBox.vue'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import type { Running } from '../connect'
import { dayAndTime } from '../when'

// A server that runs already (DM-317) -- the Panel's own among them: no file
// of the person's. A token of the project and one command, shown once; its
// first half sends the passport the box runs on, which makes the server; its
// second half registers the box. The page waits for the passport by itself,
// then shows the server's connection (ConnectBox) -- nothing is installed.

const props = defineProps<{ projectId: string }>()
const { t, locale } = useI18n()
const api = useApi()
const POLL_MS = 3000

const made = ref<Running | null>(null)
const command = ref<string | null>(null)
const error = ref<unknown>(null)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false

const base = () => apiPath`/api/v1/projects/${props.projectId}/servers/running`

async function take(): Promise<boolean> {
  error.value = null
  clearTimeout(timer)
  try {
    const found = await api.post<Running>(base())
    made.value = found
    command.value = found.command
    timer = setTimeout(() => void poll(), POLL_MS)
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

async function poll(): Promise<void> {
  const token = made.value?.token
  if (token === undefined) return
  try {
    const found = await api.get<Running>(apiPath`${base()}/${token}`)
    made.value = { ...found, command: null }
    error.value = null
    if (found.connection !== null) return // the server is made: ConnectBox waits on
  } catch (failure: unknown) {
    error.value = failure
  }
  if (!stopped) timer = setTimeout(() => void poll(), POLL_MS)
}

function until(moment: string): string {
  return dayAndTime(moment, t, locale.value, new Date(), true)
}

onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})
</script>

<template>
  <section class="box running" data-test="running">
    <p class="mu">{{ t('connect.running_lead') }}</p>
    <template v-if="made === null || made.connection === null">
      <div v-if="command && made" class="command">
        <pre data-test="running-command">{{ command }}</pre>
        <div class="btns">
          <CopyButton :text="command" :label="t('copy.copy')" test-id="copy-running-command" />
          <span class="mu">{{
            t('connect.running_run_it', { until: until(made.expires_at) })
          }}</span>
        </div>
      </div>
      <div class="btns">
        <LiveButton :look="made === null ? 'main' : undefined" :act="take" test-id="running-take">{{
          made === null ? t('connect.running_take') : t('connect.again')
        }}</LiveButton>
        <span v-if="made !== null" class="mu">{{ t('connect.again_hint') }}</span>
      </div>
      <div v-if="made !== null" class="res wait" data-test="running-waiting">
        <span class="spin" aria-hidden="true"></span>
        <div>
          <b>{{ t('connect.running_waiting') }}</b>
          <span>{{ t('connect.running_waiting_text') }}</span>
        </div>
      </div>
    </template>
    <ConnectBox v-else :server-id="made.connection.server.id" :connection="made.connection" />
    <ApiErrorNote v-if="error" :error="error" />
  </section>
</template>

<style scoped>
.running {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
}
.command pre {
  margin: 0 0 8px;
  overflow-x: auto;
  white-space: pre;
}
</style>
