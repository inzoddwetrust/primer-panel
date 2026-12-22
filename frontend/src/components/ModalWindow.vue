<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

// A window in the middle of the screen, large (DM-323; the owner's word
// 09.12, 16.12: "in the face and big", "the main requirement"): every input
// of a value and every confirmation of the Panel opens in one -- never a form
// at the foot of a page. Its first field takes the focus; Escape and a click
// on the veil close it. The body is the caller's (`mb`, `mf` -- the window's
// own parts, as ActionDialog's).
// `wide` -- a window of long lines (what a search in the logs found)
const props = defineProps<{ title: string; testId?: string; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const root = ref<HTMLElement | null>(null)
const { t } = useI18n()

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKey)
  void nextTick(() =>
    root.value
      ?.querySelector<HTMLElement>(
        'input:not([type=hidden]):not(.hidden), textarea, select, button:not(.x)',
      )
      ?.focus(),
  )
})
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="veil" data-test="veil" @click.self="emit('close')">
    <div
      ref="root"
      class="modal"
      :class="{ wide }"
      role="dialog"
      aria-modal="true"
      :aria-label="props.title"
      :data-test="props.testId ?? 'window'"
    >
      <h3 data-test="window-title">{{ props.title }}</h3>
      <!-- FIX DM-344: every window closes by its cross (and a click outside) -->
      <button
        type="button"
        class="x"
        :aria-label="t('common.close')"
        data-test="window-close"
        @click="emit('close')"
      >
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M6 6l12 12M18 6L6 18"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
          />
        </svg>
      </button>
      <slot />
    </div>
  </div>
</template>
