<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'

// The Panel's own backups (DM-228, the owner's alone): its database -- the
// passports and secrets in it -- laid on the backup server daily and by the
// button; "re-read the backup server" takes in the backups laid by hand.

interface Row {
  id: string
  made_at: string
  bytes: number
}

const { t, locale } = useI18n()
const api = useApi()
const rows = ref<Row[] | null>(null)
const store = ref(true)
const error = ref<unknown>(null)
const taken = ref<number | null>(null)

async function load(): Promise<void> {
  try {
    const found = await api.get<{ store: boolean; own: Row[] }>('/api/v1/panel/backups')
    rows.value = found.own
    store.value = found.store
  } catch (failure: unknown) {
    error.value = failure
  }
}
// read when opened: the fleet asks nothing of it before (probe DM-210)
const opened = ref(false)

function toggle(): void {
  opened.value = !opened.value
  if (opened.value && rows.value === null) void load()
}

function when(moment: string): string {
  return new Intl.DateTimeFormat(locale.value, {
    day: 'numeric',
    month: 'long',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(moment))
}

async function take(): Promise<boolean> {
  error.value = null
  try {
    await api.long('POST', '/api/v1/panel/backups')
    await load()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

async function reread(): Promise<boolean> {
  error.value = null
  try {
    const found = await api.long<{ taken: number }>('POST', '/api/v1/backups/reread')
    taken.value = found.taken
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}
</script>

<template>
  <section class="box panel-backups" data-test="panel-backups">
    <div class="head-line">
      <button
        type="button"
        class="link-btn"
        :aria-expanded="opened"
        data-test="panel-backups-open"
        @click="toggle"
      >
        <h2>{{ t('backups.panel.title') }}</h2>
      </button>
      <span v-if="opened" class="r btns">
        <LiveButton :act="take" :disabled="!store" :busy="t('live.saving')" test-id="panel-take">{{
          t('backups.panel.take')
        }}</LiveButton>
        <LiveButton :act="reread" :disabled="!store" test-id="panel-reread">{{
          t('backups.panel.reread')
        }}</LiveButton>
      </span>
    </div>
    <template v-if="opened">
      <p v-if="!store" class="hint-note warn">{{ t('backups.no_store') }}</p>
      <p v-else class="mu" data-test="panel-backups-last">
        <template v-if="rows && rows[0]"
          >{{ t('backups.panel.last', { when: when(rows[0].made_at) }) }} ·
        </template>
        <template v-else-if="rows">{{ t('backups.panel.none') }} · </template>
        {{ t('backups.panel.daily') }}
      </p>
      <p v-if="taken !== null" data-test="panel-reread-taken">
        {{ t('backups.panel.taken', { n: taken }) }}
      </p>
      <ApiErrorNote v-if="error" :error="error" />
    </template>
  </section>
</template>

<style scoped>
.panel-backups {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
  margin-top: 16px;
}
.head-line {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.panel-backups .link-btn {
  background: none;
  border: none;
  padding: 0;
  color: var(--ac);
  font: inherit;
  text-align: left;
  cursor: pointer;
  width: fit-content;
}
.panel-backups .link-btn h2 {
  margin: 0;
  color: var(--hi);
}
</style>
