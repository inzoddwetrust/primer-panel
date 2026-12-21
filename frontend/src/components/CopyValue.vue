<script setup lang="ts">
// A value that copies itself (FIX DM-344, the mock-up's address and commit):
// the value in blue with the copy mark; pressed, "Copied" beside it for a
// moment. A browser that refuses the clipboard: "select and copy by hand",
// and the value selected.
import { onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ text: string; title: string; mono?: boolean; testId?: string }>()
const { t } = useI18n()
const state = ref<'idle' | 'copied' | 'failed'>('idle')
const value = ref<HTMLElement | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined
const SAID_MS = 1500

async function copy(): Promise<void> {
  clearTimeout(timer)
  try {
    await navigator.clipboard.writeText(props.text)
    state.value = 'copied'
  } catch {
    state.value = 'failed'
    const selection = window.getSelection()
    if (value.value && selection) selection.selectAllChildren(value.value)
  }
  timer = setTimeout(() => (state.value = 'idle'), SAID_MS)
}
onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <button
    type="button"
    class="cp"
    :class="{ mono }"
    :title="title"
    :data-test="testId"
    @click.prevent="copy"
  >
    <span ref="value" data-test="copy-value">{{ text }}</span>
    <svg
      :width="mono ? 14 : 16"
      :height="mono ? 14 : 16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <rect x="9" y="9" width="12" height="12" rx="2"></rect>
      <path d="M5 15V5a2 2 0 0 1 2-2h10"></path>
    </svg>
    <span
      class="said"
      :class="{ bad: state === 'failed' }"
      aria-live="polite"
      data-test="copy-said"
      >{{ state === 'copied' ? t('copy.done') : state === 'failed' ? t('copy.failed') : '' }}</span
    >
  </button>
</template>
