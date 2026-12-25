<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import type { Connection } from '../connect'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// "Reinstall on a clean system" (DM-406, the owner's word 25.12): the server
// stays itself -- its passport, secrets, backups, history and accesses; its
// box is let go at once and one command connects the new one. A clean
// system: the newest backup of the server chosen at once (its date and what
// it holds), or none -- said plainly that the base will be empty; "Back up
// now" while a box is there -- the list comes anew once it is ready, the new
// one chosen. The product standing already: its box is connected, nothing
// installed -- the one kind of the Panel's own server. One button, no box to
// tick (the owner's word 09.12).

interface Row {
  id: string
  made_at: string
  bytes: number
  databases: number
  volumes: number
}
interface Backups {
  own: Row[]
}

const props = defineProps<{
  serverId: string
  name: string
  connected: boolean
  panel: boolean
}>()
const emit = defineEmits<{ close: []; made: [connection: Connection] }>()
const { t, locale } = useI18n()
const api = useApi()
const POLL_MS = 5000

const kind = ref<'clean' | 'running'>(props.panel ? 'running' : 'clean')
const own = ref<Row[]>([])
const chosen = ref<string>('')
const taking = ref(false)
const error = ref<unknown>(null)
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false

const base = () => apiPath`/api/v1/servers/${props.serverId}`

async function load(): Promise<Row[]> {
  const found = await api.get<Backups>(apiPath`${base()}/backups`)
  own.value = found.own
  return found.own
}

onMounted(async () => {
  try {
    const rows = await load()
    chosen.value = rows[0]?.id ?? ''
  } catch (failure: unknown) {
    error.value = failure
  }
})
onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})

// "Back up now": a backup command; the list asked again until a newer one is
// there -- then it is chosen.
async function backUp(): Promise<boolean> {
  error.value = null
  const newest = own.value[0]?.made_at ?? ''
  try {
    await api.post(apiPath`${base()}/commands`, { verb: 'backup', args: {}, confirmed: true })
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
  taking.value = true
  const look = async (): Promise<void> => {
    try {
      const rows = await load()
      const made = rows[0]
      if (made && made.made_at > newest) {
        chosen.value = made.id
        taking.value = false
        return
      }
    } catch (failure: unknown) {
      error.value = failure
    }
    if (!stopped) timer = setTimeout(() => void look(), POLL_MS)
  }
  timer = setTimeout(() => void look(), POLL_MS)
  return true
}

const restore = computed(() => (kind.value === 'clean' && chosen.value ? chosen.value : null))

async function go(): Promise<boolean> {
  error.value = null
  try {
    const made = await api.post<Connection>(apiPath`${base()}/reinstall`, {
      kind: kind.value,
      restore: restore.value,
    })
    emit('made', made)
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

function size(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`
}

function when(moment: string): string {
  return new Intl.DateTimeFormat(locale.value, {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(moment))
}
</script>

<template>
  <ModalWindow
    :title="t('reinstall.title', { name })"
    test-id="reinstall-box"
    @close="emit('close')"
  >
    <div class="mb reinstall">
      <p class="mu small">{{ t('reinstall.lead') }}</p>
      <p v-if="panel" class="hint-note" data-test="reinstall-panel">{{ t('reinstall.panel') }}</p>
      <template v-else>
        <label class="choice">
          <input v-model="kind" type="radio" value="clean" data-test="reinstall-clean" />
          <span>{{ t('reinstall.clean') }}</span>
        </label>
        <label class="choice">
          <input v-model="kind" type="radio" value="running" data-test="reinstall-running" />
          <span>{{ t('reinstall.running') }}</span>
        </label>
      </template>
      <template v-if="kind === 'clean'">
        <p v-if="own.length" class="mu small">{{ t('reinstall.backups') }}</p>
        <label v-for="row in own" :key="row.id" class="choice">
          <input v-model="chosen" type="radio" :value="row.id" :data-test="`reinstall-${row.id}`" />
          <span
            >{{ when(row.made_at) }} · {{ size(row.bytes) }} ·
            {{ t('backups.parts', { db: row.databases, vol: row.volumes }) }}</span
          >
        </label>
        <label v-if="own.length" class="choice">
          <input v-model="chosen" type="radio" value="" data-test="reinstall-none" />
          <span>{{ t('reinstall.none') }}</span>
        </label>
        <p v-else class="hint-note warn" data-test="reinstall-no-backups">
          {{ t('reinstall.no_backups') }}
        </p>
        <p v-if="own.length && !chosen" class="hint-note warn" data-test="reinstall-empty">
          {{ t('reinstall.empty') }}
        </p>
        <div v-if="connected" class="btns">
          <LiveButton :act="backUp" :disabled="taking" test-id="reinstall-backup">{{
            t('reinstall.now')
          }}</LiveButton>
          <span v-if="taking" class="mu small" data-test="reinstall-taking">{{
            t('reinstall.taking')
          }}</span>
        </div>
      </template>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <LiveButton look="main" :act="go" :busy="t('live.saving')" test-id="reinstall-go">{{
        t('reinstall.go')
      }}</LiveButton>
      <button type="button" class="btn" data-test="reinstall-cancel" @click="emit('close')">
        {{ t('common.cancel') }}
      </button>
    </div>
  </ModalWindow>
</template>

<style scoped>
.choice {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.small {
  font-size: 12px;
}
</style>
