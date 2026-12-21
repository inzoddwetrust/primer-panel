<script setup lang="ts">
// "Apply on the server" (DM-310; FIX DM-344): what applying the passport
// changes, a component a line, and one button -- "Apply on the server". The
// window opens only by "Apply" of the strip "N changes not applied", never by
// itself; it closes by its cross or a click outside. No second button: the
// change waits in the strip. DM-326: a line that puts a component below what
// stands -- a warning, not a refusal (the owner's word 20.12).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Change } from '../actions'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

const props = defineProps<{
  version: number | null
  changes: Change[] | null
  error?: unknown
  apply: () => Promise<boolean | null>
  // DM-326: a service's window -- the other changes the apply takes too
  also?: number
}>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const lower = computed(() =>
  (props.changes ?? []).filter((c) => c.lower).map((c) => `${c.component} ${c.now} → ${c.will}`),
)
</script>

<template>
  <ModalWindow :title="t('apply.title')" test-id="apply-window" @close="emit('close')">
    <div class="mb">
      <p v-if="version !== null" class="fine">{{ t('apply.lead', { n: version }) }}</p>
      <div v-if="lower.length" class="ybox" role="alert" data-test="apply-lower">
        <b>{{ t('apply.lower', { list: lower.join(', ') }) }}</b>
      </div>
      <div v-if="changes && changes.length" class="chg" data-test="apply-changes">
        <div
          v-for="change in changes"
          :key="change.component"
          :data-test="`change-${change.component}`"
          :class="{ warn: change.lower }"
        >
          <b>{{ change.component }}</b>
          <span
            >{{ change.now ?? t('apply.unknown') }} → {{ change.will ?? t('apply.by_lock') }}</span
          >
        </div>
      </div>
      <p v-else class="fine" data-test="apply-nothing">{{ t('apply.nothing') }}</p>
      <p v-if="also" class="fine" data-test="apply-also">{{ t('apply.also', { n: also }) }}</p>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <LiveButton look="main" :act="apply" :busy="t('act.busy')" test-id="apply-on-server">
        {{ t('apply.go') }}
      </LiveButton>
    </div>
  </ModalWindow>
</template>
