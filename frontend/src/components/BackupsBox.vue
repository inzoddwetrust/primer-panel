<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import type { Act } from '../actions'

// The server's backups (DM-228, the mock-up approved by the owner's words):
// the list -- when, size, databases and volumes, whose; "take a backup" (the
// card's act of `backup`, its window the card's); "restore from a backup" -- a
// backup of this server, or of another of the project (a move), confirmed by
// the server's role (the command
// `restore panel:<id>`); and, folded, the manual way when the Panel or the
// backup server does not answer -- ready commands, no product's name.

interface Row {
  id: string
  made_at: string
  bytes: number
  databases: number
  volumes: number
  server: string | null
  place: string
}
interface Backups {
  store: boolean
  own: Row[]
  others: Row[]
}

const props = defineProps<{
  serverId: string
  name: string
  role: string
  mayRestore: boolean
  // DM-228: the act "take a backup" of the card -- its window is the card's
  take: Act | null
  queue: (verb: string, all: Record<string, unknown>[]) => Promise<void>
}>()
const emit = defineEmits<{ take: [act: Act] }>()
const { t, locale } = useI18n()
const api = useApi()

const found = ref<Backups | null>(null)
const error = ref<unknown>(null)
const restoring = ref(false)
const chosen = ref<string | null>(null)
const sure = ref(false)
const manual = ref(false)

async function load(): Promise<void> {
  try {
    found.value = await api.get<Backups>(apiPath`/api/v1/servers/${props.serverId}/backups`)
  } catch (failure: unknown) {
    error.value = failure
  }
}
onMounted(() => void load())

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
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(moment))
}

const all = computed(() => [...(found.value?.own ?? []), ...(found.value?.others ?? [])])

async function restore(): Promise<boolean> {
  if (chosen.value === null) return false
  error.value = null
  const args: Record<string, unknown> = { backup: `panel:${chosen.value}` }
  // prod and preview: the machine asks the server's name (--confirm)
  if (props.role !== 'test') args['confirm'] = props.name
  try {
    await props.queue('restore', [args])
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

const commands = computed(() => [
  { what: t('backups.manual.take'), line: 'pridem backup' },
  {
    what: t('backups.manual.send'),
    line: 'scp -r /opt/pridem/backups/<run> <user>@<another server>:/opt/pridem/backups/incoming/',
  },
  { what: t('backups.manual.restore'), line: 'pridem restore /opt/pridem/backups/incoming/<run>' },
  {
    what: t('backups.manual.install'),
    line: 'pridem install --restore /opt/pridem/backups/incoming/<run>',
  },
  {
    what: t('backups.manual.seal'),
    line: `pridem backup seal <dir> --server ${props.name} --role ${props.role}`,
  },
])
</script>

<template>
  <section class="box backups" data-test="backups">
    <div class="head-line">
      <h2>{{ t('backups.title') }}</h2>
      <span class="btns">
        <button
          v-if="take"
          type="button"
          class="btn"
          :disabled="take.off !== null"
          data-test="button-backup"
          @click="emit('take', take)"
        >
          {{ t(take.label.key, take.label.params ?? {}) }}
        </button>
        <button
          v-if="mayRestore && all.length"
          type="button"
          class="btn"
          data-test="backup-restore-open"
          @click="restoring = true"
        >
          {{ t('backups.restore') }}
        </button>
      </span>
    </div>
    <p v-if="found && !found.store" class="hint-note warn" data-test="backups-no-store">
      {{ t('backups.no_store') }}
    </p>
    <ApiErrorNote v-if="error" :error="error" />
    <p v-if="found && found.own.length === 0" class="mu" data-test="backups-none">
      {{ t('backups.none') }}
    </p>
    <div v-for="row in found?.own ?? []" :key="row.id" class="row" :data-test="`backup-${row.id}`">
      <span>{{ when(row.made_at) }}</span>
      <span class="mu">{{ size(row.bytes) }}</span>
      <span class="mu">{{ t('backups.parts', { db: row.databases, vol: row.volumes }) }}</span>
    </div>

    <!-- changed by DM-323: a window in the middle of the screen -->
    <ModalWindow
      v-if="restoring"
      :title="t('backups.restore_title', { name })"
      test-id="backup-restore"
      @close="restoring = false"
    >
      <div class="mb restore">
        <p class="mu small">{{ t('backups.own') }}</p>
        <label v-for="row in found?.own ?? []" :key="row.id" class="choice">
          <input v-model="chosen" type="radio" :value="row.id" :data-test="`choose-${row.id}`" />
          <span
            >{{ when(row.made_at) }} · {{ size(row.bytes) }} ·
            {{ t('backups.parts', { db: row.databases, vol: row.volumes }) }}</span
          >
        </label>
        <template v-if="found?.others.length">
          <p class="mu small">{{ t('backups.others') }}</p>
          <label v-for="row in found.others" :key="row.id" class="choice">
            <input v-model="chosen" type="radio" :value="row.id" :data-test="`choose-${row.id}`" />
            <span
              >{{ t('backups.from', { server: row.server ?? '' }) }} · {{ when(row.made_at) }} ·
              {{ size(row.bytes) }}</span
            >
          </label>
        </template>
        <p class="danger-line">{{ t('backups.replaces') }}</p>
        <label class="choice">
          <input v-model="sure" type="checkbox" data-test="restore-sure" />
          <span>{{ t('backups.sure', { name }) }}</span>
        </label>
      </div>
      <div class="mf">
        <LiveButton
          look="danger"
          :act="restore"
          :disabled="!chosen || !sure"
          :busy="t('live.saving')"
          test-id="restore-go"
          >{{ t('backups.restore_go') }}</LiveButton
        >
        <button type="button" class="btn" @click="restoring = false">
          {{ t('common.cancel') }}
        </button>
      </div>
    </ModalWindow>

    <button
      type="button"
      class="link-btn"
      :aria-expanded="manual"
      data-test="backups-manual-open"
      @click="manual = !manual"
    >
      {{ t('backups.manual.title') }}
    </button>
    <div v-if="manual" class="manual" data-test="backups-manual">
      <p class="mu small">{{ t('backups.manual.hint') }}</p>
      <div v-for="command in commands" :key="command.line" class="cmd">
        <span class="mu small">{{ command.what }}</span>
        <code class="mono">{{ command.line }}</code>
        <CopyButton :text="command.line" />
      </div>
    </div>
  </section>
</template>

<style scoped>
/* FIX DM-344: a card of the mock-up's look, under the columns */
.backups {
  gap: 4px;
}
.head-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.backups .row > span:first-child {
  flex: 1 1 220px;
}
.manual {
  display: flex;
  flex-direction: column;
  gap: 10px;
  border-top: 1px solid var(--bd);
  padding-top: 14px;
}
.choice {
  display: flex;
  gap: 12px;
  align-items: center;
}
.cmd {
  display: flex;
  flex-direction: column;
  gap: 4px;
  overflow-x: auto;
  padding: 12px 16px;
}
.cmd code {
  white-space: pre;
}
.small {
  font-size: 12px;
}
.backups .link-btn {
  background: none;
  border: none;
  padding: 0;
  color: var(--ac);
  font: inherit;
  font-size: 13px;
  text-align: left;
  width: fit-content;
}
.backups .link-btn h2 {
  font-size: 13px;
  font-weight: 400;
  color: var(--ac);
}
</style>
