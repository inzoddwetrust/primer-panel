<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

// A window in the middle of the screen, large (DM-323; the owner's word
// 09.12, 16.12: "in the face and big", "the main requirement"): every input
// of a value and every confirmation of the Panel opens in one -- never a form
// at the foot of a page. Its first field takes the focus; Escape and a click
// on the veil close it. The body is the caller's (`mb`, `mf` -- the window's
// own parts, as ActionDialog's).
const props = defineProps<{ title: string; testId?: string }>()
const emit = defineEmits<{ close: [] }>()
const root = ref<HTMLElement | null>(null)

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKey)
  void nextTick(() =>
    root.value
      ?.querySelector<HTMLElement>(
        'input:not([type=hidden]):not(.hidden), textarea, select, button',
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
      role="dialog"
      aria-modal="true"
      :aria-label="props.title"
      :data-test="props.testId ?? 'window'"
    >
      <h3 data-test="window-title">{{ props.title }}</h3>
      <slot />
    </div>
  </div>
</template>
