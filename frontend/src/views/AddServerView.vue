<script setup lang="ts">
import LiveButton from '../components/LiveButton.vue'
import CopyButton from '../components/CopyButton.vue'
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import { useRuntimeConfig } from '../config-key'
import { useMeStore } from '../stores/me'

// A new server of a project (DM-157): a one-time registration token -- shown
// once, here, never again -- the command a box registers with, and the wait
// for it. The token goes into the box's environment, never its arguments
// (DM-139); the command starts with a space, which keeps it out of bash's
// history for root on Ubuntu (ignorespace) -- the screen promises no more.
// What a box may answer and the release are the API's.
interface Issued {
  id: string
  token: string
  expires_at: string
  release: string
  install_url: string
  box_refusals: string[]
}
interface State {
  used_at: string | null
  expires_at: string
  server: { id: string; name: string } | null
}

const props = defineProps<{ projectId: string }>()
const POLL_MS = 5_000
const { t, te } = useI18n()
const api = useApi()
const config = useRuntimeConfig()
const issued = ref<Issued | null>(null)
const state = ref<State | null>(null)
const expired = ref(false)
const error = ref<unknown>(null)
let timer: ReturnType<typeof setInterval> | undefined

const command = computed(() =>
  issued.value
    ? ` PRIDEM_REGISTER_TOKEN=${issued.value.token} pridem register --panel ${config.apiOrigin}`
    : '',
)

function stop(): void {
  clearInterval(timer)
  timer = undefined
}

async function poll(): Promise<void> {
  if (!issued.value) return
  try {
    state.value = await api.get<State>(
      apiPath`/api/v1/projects/${props.projectId}/registration-tokens/${issued.value.id}`,
    )
    expired.value = !state.value.used_at && new Date(state.value.expires_at) <= new Date()
    if (state.value.used_at || expired.value) stop()
  } catch (failure: unknown) {
    error.value = failure
    stop()
  }
}

async function issue(): Promise<boolean> {
  stop()
  error.value = null
  state.value = null
  expired.value = false
  try {
    issued.value = await api.post<Issued>(
      apiPath`/api/v1/projects/${props.projectId}/registration-tokens`,
    )
    timer = setInterval(() => void poll(), POLL_MS)
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

onBeforeUnmount(stop)

// The canvas' board "Подключить сервер" (DM-221): the steps, the command in
// its frame with "copy", the wait, "something went wrong?" -- with today's
// way to connect (DM-157; one command alone is DM-219).
const { me } = storeToRefs(useMeStore())
const projectName = computed(
  () =>
    me.value?.projects.find((access) => access.project.id === props.projectId)?.project.name ?? '',
)
const minutesLeft = computed(() => {
  if (!issued.value) return 0
  const left = new Date(issued.value.expires_at).getTime() - Date.now()
  return Math.max(0, Math.round(left / 60000))
})
</script>

<template>
  <main class="wrap narrow add-server">
    <div class="crumb">
      <RouterLink :to="{ name: 'projects' }">{{ t('menu.projects') }}</RouterLink> /
      <RouterLink :to="{ name: 'project', params: { projectId } }">{{
        projectName || t('add_server.project')
      }}</RouterLink>
      / {{ t('add_server.link') }}
    </div>
    <h1>
      {{
        projectName ? t('add_server.heading_of', { project: projectName }) : t('add_server.heading')
      }}
    </h1>
    <p class="lead">{{ t('add_server.lead') }}</p>
    <ApiErrorNote v-if="error" :error="error" />
    <div v-if="!issued" class="line">
      <LiveButton look="main" :act="issue" test-id="issue">
        {{ t('add_server.issue') }}
      </LiveButton>
    </div>
    <template v-else>
      <ol class="steps">
        <li>
          <span class="num">1</span>
          <span
            ><b>{{ t('add_server.step_machine', { release: issued.release }) }}</b> <br /><span
              class="mu"
              data-test="needs"
            >
              {{ t('add_server.needs', { release: issued.release }) }}</span
            ></span
          >
        </li>
      </ol>
      <div class="cmd">
        <pre data-test="install">curl -fsSLO {{ issued.install_url }} && bash install.sh</pre>
      </div>
      <ol class="steps" start="2">
        <li>
          <span class="num">2</span
          ><span
            ><b>{{ t('add_server.step_product') }}</b></span
          >
        </li>
        <li>
          <span class="num">3</span
          ><span
            ><b>{{ t('add_server.step_register') }}</b></span
          >
        </li>
      </ol>
      <div class="cmd">
        <pre id="connect-command" data-test="command">{{ command }}</pre>
        <div class="bar">
          <CopyButton
            :text="command.trim()"
            target="connect-command"
            :label="t('add_server.copy')"
            test-id="copy-command"
          />
          <span data-test="once">{{ t('add_server.left', { n: minutesLeft }) }}</span>
        </div>
      </div>
      <p class="cap" data-test="warning">{{ t('add_server.warning') }}</p>
      <div v-if="state?.server" class="wait" data-test="registered">
        <span class="ic" aria-hidden="true"></span>
        <div>
          <b>{{ t('add_server.used') }}</b
          >{{ ' '
          }}<RouterLink :to="{ name: 'server', params: { serverId: state.server.id } }">
            {{ state.server.name }}
          </RouterLink>
        </div>
      </div>
      <div v-else-if="expired" class="wait" data-test="expired">
        <span class="st bad"></span>
        <div>
          <b>{{ t('add_server.expired') }}</b>
          <LiveButton :act="issue" test-id="again">{{ t('add_server.again') }}</LiveButton>
        </div>
      </div>
      <div v-else class="wait" data-test="waiting">
        <span class="spin"></span>
        <div>
          <b>{{ t('add_server.waiting') }}</b
          ><br />
          <span>{{ t('add_server.waiting_hint') }}</span>
        </div>
      </div>
      <details>
        <summary>{{ t('add_server.refusals') }}</summary>
        <ul data-test="refusals">
          <li v-for="code in issued.box_refusals" :key="code">
            {{ te(`add_server.refusal.${code}`) ? t(`add_server.refusal.${code}`) : code }}
            <!-- the code the server prints in its terminal, to match it here -->
            <code class="mono mu">{{ code }}</code>
          </li>
        </ul>
      </details>
    </template>
  </main>
</template>

<style scoped>
.narrow h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  color: var(--hi);
}
.steps + .cmd,
.cmd + .steps {
  margin-top: -6px;
}
</style>
