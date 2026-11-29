<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import LiveButton from './LiveButton.vue'

// A confirmation (R-18): with `expected` the person types it -- a slug, a
// Telegram id -- before the action goes; without it, yes or no. Changed by
// DM-229: "yes" is a live button -- given `act`, it runs the request itself
// (a spinner, inactive while it goes, a flash after); without it, it says
// `confirm` and the page goes on.
const props = defineProps<{
  message: string
  expected?: string | null
  act?: () => Promise<unknown>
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
  <div role="dialog" class="confirm" data-test="confirm">
    <p data-test="confirm-message">{{ message }}</p>
    <input v-if="expected" v-model="typed" data-test="confirm-input" />
    <div class="btns">
      <LiveButton look="main" :act="yes" :disabled="!ready" test-id="confirm-yes">
        {{ t('common.yes') }}
      </LiveButton>
      <button type="button" class="btn" data-test="confirm-no" @click="emit('cancel')">
        {{ t('common.no') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.confirm {
  border: 1px solid var(--color-brand-primary);
  padding: 0.5rem;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
