<script setup lang="ts">
// "Apply on the server" (DM-310, the owner's word 14.12; the mock-up
// approved): one window for every role -- what applying the passport changes,
// a component a line ("Component · Now · Will be"), and two buttons: "Apply on
// the server" (the passport's `update`, then the command's screen) and
// "Later". No tick "I understand" on prod: the owner's word 09.12, no brakes.
// DM-326: a line that puts a component below what stands -- a warning, not a
// refusal (the owner's word 20.12).
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Change } from '../actions'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'

const props = defineProps<{
  version: number | null
  changes: Change[] | null
  error?: unknown
  apply: () => Promise<boolean>
  // DM-326: a service's window -- the other changes the apply takes too
  also?: number
}>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const root = ref<HTMLElement | null>(null)
const lower = computed(() =>
  (props.changes ?? []).filter((c) => c.lower).map((c) => `${c.component} ${c.now} → ${c.will}`),
)

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKey)
  void nextTick(() => root.value?.querySelector<HTMLElement>('button')?.focus())
})
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="veil" data-test="veil" @click.self="emit('close')">
    <div
      ref="root"
      class="modal apply"
      role="dialog"
      aria-modal="true"
      aria-labelledby="apply-title"
      data-test="apply-window"
    >
      <h3 id="apply-title">{{ t('apply.title') }}</h3>
      <div class="mb">
        <p v-if="version !== null">{{ t('apply.lead', { n: version }) }}</p>
        <p v-if="lower.length" class="note warn big-warn" role="alert" data-test="apply-lower">
          <b>{{ t('apply.lower', { list: lower.join(', ') }) }}</b>
        </p>
        <table v-if="changes && changes.length" class="changes" data-test="apply-changes">
          <thead>
            <tr>
              <th>{{ t('apply.component') }}</th>
              <th>{{ t('apply.now') }}</th>
              <th>{{ t('apply.will') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="change in changes"
              :key="change.component"
              :data-test="`change-${change.component}`"
              :class="{ warn: change.lower }"
            >
              <td>{{ change.component }}</td>
              <td class="mono">{{ change.now ?? t('apply.unknown') }}</td>
              <td class="mono">{{ change.will ?? t('apply.by_lock') }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="mu" data-test="apply-nothing">{{ t('apply.nothing') }}</p>
        <p v-if="also" class="mu" data-test="apply-also">{{ t('apply.also', { n: also }) }}</p>
        <ApiErrorNote v-if="error" :error="error" />
      </div>
      <div class="mf">
        <button type="button" class="btn" data-test="apply-later" @click="emit('close')">
          {{ t('apply.later') }}
        </button>
        <LiveButton look="main" :act="apply" :busy="t('act.busy')" test-id="apply-on-server">
          {{ t('apply.go') }}
        </LiveButton>
      </div>
    </div>
  </div>
</template>

<style scoped>
.changes {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.changes th,
.changes td {
  text-align: left;
  padding: 6px 8px;
  border-bottom: 1px solid var(--bd);
  overflow-wrap: anywhere;
}
.changes tr.warn td {
  color: var(--warn);
}
.big-warn {
  font-size: 15px;
}
.changes th {
  color: var(--mu);
  font-weight: 500;
}
</style>
