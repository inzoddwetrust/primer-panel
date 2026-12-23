<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import type { Connection } from '../connect'
import { dayAndTime } from '../when'

// A server waiting for its box (DM-241, board "Подключить сервер"): the one
// command -- when this page made it (a token is shown once) -- with "copy";
// "a command again" (the old one stops); then, by itself, where the box is:
// connected, its passport taken, its product being installed -- a link to
// the run of `install`; changed by DM-317: a server that came running is
// connected and nothing is installed. Changed by DM-377 (the owner's word
// 23.12): once the installation runs the page goes to its run by itself, and
// one that never began -- refused, expired -- to its command, which says why;
// this page is not kept behind: "back" does not lead to where it leaves from.

const props = defineProps<{ serverId: string; connection?: Connection | null }>()
const { t, locale } = useI18n()
const api = useApi()
const router = useRouter()
const POLL_MS = 3000

interface InstallState {
  state: string
  run_id: string | null
}

const now = ref<Connection | null>(props.connection ?? null)
const command = ref<string | null>(props.connection?.command ?? null)
const install = ref<InstallState | null>(null)
const error = ref<unknown>(null)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false

const base = () => apiPath`/api/v1/servers/${props.serverId}`

async function poll(): Promise<void> {
  try {
    const found = await api.get<Connection>(apiPath`${base()}/connect`)
    now.value = { ...found, command: null }
    if (found.install) {
      install.value = await api.get<InstallState>(apiPath`${base()}/commands/${found.install}`)
      if (!stopped && (await gone(found.install, install.value))) return
    }
  } catch (failure: unknown) {
    error.value = failure
  }
  // DM-317: a server that came running is done once registered -- no install
  const done = install.value?.run_id != null || (now.value?.running === true && registered())
  if (!stopped && !done) timer = setTimeout(() => void poll(), POLL_MS)
}

// Whether the page went to the installation (DM-377).
async function gone(commandId: string, now: InstallState): Promise<boolean> {
  const serverId = props.serverId
  if (now.run_id !== null) {
    await router.replace({ name: 'run', params: { serverId, runId: now.run_id } })
    return true
  }
  if (now.state !== 'refused' && now.state !== 'expired') return false
  await router.replace({ name: 'command', params: { serverId, commandId } })
  return true
}

function registered(): boolean {
  return now.value?.state === 'registered'
}

async function again(): Promise<boolean> {
  error.value = null
  try {
    const made = await api.post<Connection>(apiPath`${base()}/connect`)
    command.value = made.command
    now.value = made
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

function until(moment: string | null): string {
  return moment ? dayAndTime(moment, t, locale.value, new Date(), true) : ''
}

onMounted(() => void poll())
onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})
</script>

<template>
  <section class="box connect-box" data-test="connect-box">
    <template v-if="now?.state !== 'registered'">
      <div v-if="command" class="command">
        <pre data-test="command">{{ command }}</pre>
        <div class="btns">
          <CopyButton :text="command" :label="t('copy.copy')" test-id="copy-command" />
          <span class="mu">{{
            t('connect.run_it', { until: until(now?.expires_at ?? null) })
          }}</span>
        </div>
      </div>
      <div class="btns">
        <LiveButton :act="again" test-id="again">{{ t('connect.again') }}</LiveButton>
        <span class="mu">{{ t('connect.again_hint') }}</span>
      </div>
      <div class="res wait" data-test="waiting">
        <span class="spin" aria-hidden="true"></span>
        <div>
          <b>{{ t('connect.waiting') }}</b>
          <span>{{ t('connect.waiting_text') }}</span>
        </div>
      </div>
    </template>
    <ul v-else class="steps" data-test="steps">
      <li data-test="step-registered">
        <span class="cdot ok"></span>{{ t('connect.registered') }}
      </li>
      <!-- DM-317: a server that came running -- nothing is installed -->
      <li v-if="now?.running" data-test="step-running">
        <span class="cdot ok"></span>{{ t('connect.running_registered') }}
      </li>
      <li v-else-if="install && install.state !== 'queued'" data-test="step-passport">
        <span class="cdot ok"></span>{{ t('connect.passport_given') }}
      </li>
      <li v-else data-test="step-passport-wait">
        <span class="spin small" aria-hidden="true"></span>{{ t('connect.passport_wait') }}
      </li>
      <li v-if="now?.install" data-test="step-install">
        <!-- changed by DM-323: the installation's progress is a link, no spinner -->
        <span class="cdot run" aria-hidden="true"></span>{{ t('connect.installing') }}{{ ' ' }}
        <RouterLink
          v-if="install?.run_id"
          :to="{ name: 'run', params: { serverId, runId: install.run_id } }"
          data-test="install-run"
          >{{ t('connect.install_run') }}</RouterLink
        >
        <RouterLink
          v-else
          :to="{ name: 'command', params: { serverId, commandId: now.install } }"
          data-test="install-command"
          >{{ t('connect.install_run') }}</RouterLink
        >
      </li>
    </ul>
    <p v-if="!now?.running" class="mu small">{{ t('connect.later') }}</p>
    <ApiErrorNote v-if="error" :error="error" />
    <RouterLink :to="{ name: 'server', params: { serverId } }" data-test="to-server">{{
      t('connect.to_server')
    }}</RouterLink>
  </section>
</template>

<style scoped>
.connect-box {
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
.steps {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.steps li {
  display: flex;
  align-items: center;
  gap: 8px;
}
.cdot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--mu);
}
.cdot.ok {
  background: var(--ok);
}
.cdot.run {
  background: var(--ac);
}
.spin.small {
  width: 12px;
  height: 12px;
  flex: 0 0 12px;
}
.small {
  font-size: 12px;
}
</style>
