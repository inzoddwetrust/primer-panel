<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// A confirmation (R-18): with `expected` the person types it -- a slug, a
// Telegram id -- before the action goes; without it, yes or no. Changed by
// DM-229: "yes" is a live button -- given `act`, it runs the request itself
// (a spinner, inactive while it goes, a flash after); without it, it says
// `confirm` and the page goes on. Changed by DM-323: a window in the middle of
// the screen, large -- never a box in the page.
const props = defineProps<{
  message: string
  expected?: string | null
  act?: () => Promise<unknown>
  title?: string
}>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const { t } = useI18n()
const typed = ref('')
const ready = computed(() => !props.expected || typed.value === props.expected)

async function yes(): Promise<unknown> {
  if (props.act) return props.act()
  emit('confirm')
  return null
}
</script>

<template>
  <ModalWindow :title="title ?? t('common.sure')" test-id="confirm-window" @close="emit('cancel')">
    <div class="mb confirm" data-test="confirm">
      <p data-test="confirm-message">{{ message }}</p>
      <input v-if="expected" v-model="typed" class="field" data-test="confirm-input" />
    </div>
    <div class="mf">
      <button type="button" class="btn" data-test="confirm-no" @click="emit('cancel')">
        {{ t('common.no') }}
      </button>
      <LiveButton look="main" :act="yes" :disabled="!ready" test-id="confirm-yes">
        {{ t('common.yes') }}
      </LiveButton>
    </div>
  </ModalWindow>
</template>
