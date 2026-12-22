<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// "Copy for AI" (DM-323, the owner's word 16.12: the screenshots do not fit):
// the server in one text, made by the API (GET .../ai -- no secret's value in
// it), put on the clipboard; a browser that refuses the clipboard -- the text
// in a window, selected, to copy by hand.
const props = defineProps<{ load: () => Promise<string> }>()

const { t } = useI18n()
const shown = ref<string | null>(null)
const error = ref<unknown>(null)
const pre = ref<HTMLElement | null>(null)

async function copy(): Promise<boolean> {
  error.value = null
  let text: string
  try {
    text = await props.load()
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    shown.value = text
    setTimeout(() => {
      const node = pre.value
      const selection = window.getSelection()
      if (node && selection) selection.selectAllChildren(node)
    })
    return false
  }
}
</script>

<template>
  <span class="ai">
    <LiveButton :act="copy" :busy="t('ai.busy')" :done="t('ai.done')" test-id="copy-ai">
      {{ t('ai.copy') }}
    </LiveButton>
    <ApiErrorNote v-if="error" :error="error" />
    <ModalWindow
      v-if="shown !== null"
      :title="t('ai.copy')"
      test-id="ai-window"
      @close="shown = null"
    >
      <div class="mb">
        <p class="mu">{{ t('ai.by_hand') }}</p>
        <pre ref="pre" class="mono ai-text" data-test="ai-text">{{ shown }}</pre>
      </div>
      <div class="mf">
        <button type="button" class="btn" @click="shown = null">{{ t('common.close') }}</button>
      </div>
    </ModalWindow>
  </span>
</template>

<style scoped>
.ai {
  display: contents;
}
.ai-text {
  max-height: 50vh;
  overflow: auto;
  white-space: pre-wrap;
  margin: 0;
  font-size: 12px;
}
</style>
