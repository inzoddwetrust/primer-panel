<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import ActIcon from './ActIcon.vue'
import { useI18n } from 'vue-i18n'

// "Copy" that answers (DM-221 fix 2): "Copied" for a moment when the
// clipboard took the text; when it refused (no clipboard: a page not on
// https, a browser that says no) -- "did not copy, select it and copy by
// hand" and the text selected already: the element `target` names, or the
// text itself shown here when nothing on the page holds it. Changed by
// DM-229: a tick and a green flash on success, a red flash on refusal.
// `icon` (the owner's word 22.12): in a row the button is a mark, its word
// the title; "Copied" is said by the tick and the flash.
const props = defineProps<{
  text: string
  target?: string
  label?: string
  testId?: string
  icon?: boolean
}>()
const { t } = useI18n()
const state = ref<'idle' | 'copied' | 'failed'>('idle')
const own = ref<HTMLElement | null>(null)
const said = computed(() =>
  state.value === 'copied' ? t('copy.done') : (props.label ?? t('copy.copy')),
)
let timer: ReturnType<typeof setTimeout> | undefined

const COPIED_MS = 2000

function select(element: HTMLElement): void {
  const range = document.createRange()
  range.selectNodeContents(element)
  const selection = window.getSelection()
  selection?.removeAllRanges()
  selection?.addRange(range)
}

async function copy(): Promise<void> {
  clearTimeout(timer)
  try {
    await navigator.clipboard.writeText(props.text)
    state.value = 'copied'
    timer = setTimeout(() => (state.value = 'idle'), COPIED_MS)
  } catch {
    state.value = 'failed'
    await nextTick()
    const shown = props.target ? document.getElementById(props.target) : null
    const element = shown ?? own.value
    if (element) select(element)
  }
}

onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <span class="copy">
    <button
      type="button"
      class="btn"
      :class="{ 'flash-ok': state === 'copied', 'flash-err': state === 'failed', 'sm ico': icon }"
      :title="icon ? said : undefined"
      :aria-label="icon ? said : undefined"
      :data-test="testId"
      @click="copy"
    >
      <svg
        v-if="state === 'copied'"
        class="tick"
        width="12"
        height="12"
        viewBox="0 0 16 16"
        aria-hidden="true"
      >
        <path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2" />
      </svg>
      <ActIcon v-else-if="icon" verb="copy" />
      <template v-if="!icon">{{ said }}</template>
    </button>
    <span v-if="state === 'failed'" class="mu failed" role="status" data-test="copy-failed">{{
      t('copy.failed')
    }}</span>
    <pre v-if="state === 'failed' && !target" ref="own" data-test="copy-text">{{ text }}</pre>
  </span>
</template>

<style scoped>
.copy {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.failed {
  font-size: 12px;
}
.copy pre {
  flex-basis: 100%;
  margin: 0;
}
</style>
