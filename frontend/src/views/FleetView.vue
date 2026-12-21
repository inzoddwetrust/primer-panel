<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import CopyButton from '../components/CopyButton.vue'
import StoreEvery from '../components/StoreEvery.vue'
import { attentionOf, awaitingFresh, updateDue, type FleetServer } from '../fleet'
import { useMeStore } from '../stores/me'
import { ago, date, dayAndTime } from '../when'
import { verbWord } from '../words'

// The fleet (DM-154): the servers a person sees, in the API's order -- red
// first; the page knows no rule of red and sorts nothing. Every field is
// what the box sent; one with no data says so -- never a zero it did not get.
// Read again every REFRESH_MS while the page is open. Changed by DM-221: the
// canvas' board "Серверы" -- four facts over the table, the words of the
// dictionary (src/words.ts) for every internal name.
const REFRESH_MS = 30_000

const { t, te, locale } = useI18n()
const { me } = storeToRefs(useMeStore())
const api = useApi()
const servers = ref<FleetServer[] | null>(null)
const error = ref<unknown>(null)
let timer: ReturnType<typeof setInterval> | undefined

async function load(): Promise<void> {
  try {
    servers.value = await api.get<FleetServer[]>('/api/v1/servers')
    error.value = null
  } catch (failure: unknown) {
    error.value = failure
  }
}

onMounted(() => {
  void load()
  timer = setInterval(() => void load(), REFRESH_MS)
})
onBeforeUnmount(() => clearInterval(timer))

type Look = 'ok' | 'warn' | 'err'

// A server's state as the canvas says it: working; offline (no heartbeat);
// needing attention (any other reason of the API).
function stateOf(server: FleetServer): { look: Look; key: string } {
  // DM-241: a server waiting for its box -- nothing is wrong with it
  if (server.connected === false) return { look: 'warn', key: 'connect.waits' }
  if (server.reasons.includes('no-heartbeat')) return { look: 'err', key: 'w.state.offline' }
  // changed by DM-241: an update of the machine is no reason for attention
  if (attentionOf(server).length > 0) return { look: 'warn', key: 'w.state.attention' }
  if (server.heartbeat_at === null) return { look: 'warn', key: 'w.state.unknown' }
  return { look: 'ok', key: 'w.state.ok' }
}

const summary = computed(() => {
  const all = servers.value ?? []
  const offline = all.filter((s) => s.reasons.includes('no-heartbeat')).length
  // changed by DM-241: a machine behind is "an update", not "not working"
  const attention = all.filter((s) => attentionOf(s).length > 0)
  // "everywhere" only of what is known: a server with no data is not counted
  // as up to date (DM-221 fix 2)
  const known = all.filter((s) => s.machine_version !== null).length
  const behind = all.filter(
    (s) =>
      s.machine_version !== null && s.machine_version !== s.machine_release && !awaitingFresh(s),
  ).length
  const ssl = all
    .map((s) => s.ssl)
    .filter((x): x is NonNullable<FleetServer['ssl']> => x !== null)
    .sort((a, b) => a.expires.localeCompare(b.expires))[0]
  const reasons = [...new Set(attention.flatMap((s) => attentionOf(s)))]
  return {
    working: all.length - attention.length,
    total: all.length,
    offline,
    attention: attention.length,
    reasons,
    behind,
    known,
    release: all[0]?.machine_release ?? '',
    ssl: ssl ?? null,
  }
})

// "Подключить сервер": the connection's own screen, its project chosen there
// (changed by DM-244, the customer's comfort: not the list of projects).
const connect = { name: 'connect' }
const storeOpen = ref(false)
// shown to who may add a server somewhere
const mayConnect = computed(
  () =>
    (me.value?.is_superadmin ?? false) ||
    (me.value?.projects ?? []).some((p) => p.permissions.includes('servers')),
)

function lastAction(server: FleetServer): string {
  const verdict = server.verdict
  if (verdict === null) return t('fleet.no_data')
  return verbWord(verdict.verb, 'done', t, te)
}
</script>

<template>
  <main class="wrap fleet">
    <div class="head">
      <h1>{{ t('fleet.heading') }}</h1>
      <button
        v-if="me?.store && (me.is_superadmin || mayConnect)"
        type="button"
        class="btn right"
        data-test="store-every-open"
        @click="storeOpen = true"
      >
        {{ t('fleet.store_button', { store: me.store }) }}
      </button>
      <RouterLink
        v-if="mayConnect"
        class="btn main"
        :class="{ right: !me?.store }"
        :to="connect"
        data-test="connect"
        >{{ t('fleet.connect') }}</RouterLink
      >
    </div>
    <!-- DM-246: every server's passport against its copy in GitHub -->
    <StoreEvery v-if="storeOpen && me?.store" :store="me.store" @close="storeOpen = false" />
    <ApiErrorNote v-if="error" :error="error" />
    <template v-if="servers === null">
      <div class="cards" aria-busy="true" data-test="loading">
        <div v-for="n in 4" :key="n" class="card"><div class="skeleton"></div></div>
      </div>
    </template>
    <div v-else-if="servers.length === 0" class="box">
      <p class="empty" data-test="no-servers">{{ t('fleet.none') }}</p>
    </div>
    <template v-else>
      <div class="cards" data-test="summary">
        <div class="card" data-test="sum-working">
          <span>{{ t('fleet.sum.working') }}</span>
          <b>{{ t('fleet.sum.of', { n: summary.working, total: summary.total }) }}</b>
          <em>{{
            summary.offline === 0
              ? t('fleet.sum.all_online')
              : t('fleet.sum.offline', { n: summary.offline })
          }}</em>
        </div>
        <div class="card" data-test="sum-attention">
          <span>{{ t('fleet.sum.attention') }}</span>
          <b>{{ summary.attention }}</b>
          <em>{{
            summary.attention === 0
              ? t('fleet.sum.no_errors')
              : summary.reasons.map((r) => t(`w.reason.${r}`)).join(', ')
          }}</em>
        </div>
        <div class="card" data-test="sum-machine">
          <span>{{ t('fleet.sum.machine') }}</span>
          <template v-if="summary.known === 0">
            <b>{{ t('fleet.no_data') }}</b>
            <em></em>
          </template>
          <template v-else>
            <b>{{ summary.behind === 0 ? t('fleet.sum.current') : t('fleet.sum.behind') }}</b>
            <em v-if="summary.known < summary.total">{{
              t('fleet.sum.known_of', {
                known: summary.known,
                total: summary.total,
                release: summary.release,
              })
            }}</em>
            <em v-else>{{
              summary.behind === 0
                ? t('fleet.sum.everywhere', { release: summary.release })
                : t('fleet.sum.behind_on', { n: summary.behind, release: summary.release })
            }}</em>
          </template>
        </div>
        <div class="card" data-test="sum-ssl">
          <span>{{ t('fleet.sum.ssl') }}</span>
          <template v-if="summary.ssl">
            <b>{{ date(summary.ssl.expires, locale) }}</b>
            <em>{{
              summary.ssl.renews_from ? t('fleet.sum.renews_itself') : t('fleet.sum.renew_by_hand')
            }}</em>
          </template>
          <template v-else>
            <b>{{ t('fleet.no_data') }}</b>
            <em></em>
          </template>
        </div>
      </div>
      <div class="tbl">
        <table data-test="fleet">
          <thead>
            <tr>
              <th scope="col">{{ t('fleet.server') }}</th>
              <th scope="col">{{ t('fleet.project') }}</th>
              <th scope="col">{{ t('fleet.state') }}</th>
              <th scope="col">{{ t('fleet.last_action') }}</th>
              <th scope="col">{{ t('fleet.heartbeat') }}</th>
              <th scope="col">{{ t('fleet.ip') }}</th>
              <th scope="col">{{ t('fleet.machine') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="server in servers"
              :key="server.id"
              :class="{ red: server.reasons.length > 0 }"
              :data-test="`server-${server.name}`"
            >
              <td data-test="name">
                <RouterLink class="nm" :to="{ name: 'server', params: { serverId: server.id } }">
                  {{ server.name }}
                </RouterLink>
                <div class="mu small" data-test="role">{{ t(`w.role.${server.role}`) }}</div>
              </td>
              <td data-test="project">{{ server.project.name }}</td>
              <td data-test="reasons">
                <span class="pill" :class="stateOf(server).look"
                  ><i></i>{{ t(stateOf(server).key) }}</span
                >
                <div v-if="attentionOf(server).length > 0" class="mu small">
                  <span
                    v-for="reason in attentionOf(server)"
                    :key="reason"
                    class="reason"
                    :data-test="`reason-${reason}`"
                    >{{ t(`w.reason.${reason}`) }}</span
                  >
                </div>
                <!-- DM-241: an update of the machine, apart from what needs a person -->
                <div v-if="updateDue(server)" class="mu small" data-test="update-due">
                  {{ t('fleet.update_due') }}
                </div>
                <div v-else-if="awaitingFresh(server)" class="mu small" data-test="awaiting-fresh">
                  {{ t('fleet.awaiting_fresh') }}
                </div>
              </td>
              <td data-test="verdict">
                <template v-if="server.verdict === null">{{ t('fleet.no_data') }}</template>
                <template v-else>
                  {{ lastAction(server) }}
                  <div class="mu small">
                    {{ dayAndTime(server.verdict.finished, t, locale) }} ·
                    {{ t(`w.result.${server.verdict.result}`) }}
                    <span v-if="!server.verdict.verified">· {{ t('fleet.unverified') }}</span>
                  </div>
                </template>
              </td>
              <td data-test="heartbeat">
                {{
                  server.heartbeat_at === null
                    ? t('fleet.no_data')
                    : ago(server.heartbeat_at, t, new Date(), true)
                }}
              </td>
              <!-- DM-310: the server's address, as its box's heartbeat came -->
              <td data-test="ip">
                <template v-if="server.ip">
                  <span class="mono">{{ server.ip }}</span>
                  <CopyButton :text="server.ip" :test-id="`copy-ip-${server.name}`" />
                </template>
                <template v-else>{{ t('fleet.no_data') }}</template>
              </td>
              <td data-test="machine">{{ server.machine_version ?? t('fleet.no_data') }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </main>
</template>

<style scoped>
.small {
  font-size: 14px;
}
td[data-test='ip'] {
  white-space: nowrap;
}
td[data-test='ip'] :deep(.copy) {
  margin-left: 8px;
  vertical-align: middle;
}
td[data-test='ip'] :deep(.btn) {
  height: 36px;
  padding: 0 12px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  color: var(--ac);
}
.reason + .reason::before {
  content: ' · ';
}
</style>
