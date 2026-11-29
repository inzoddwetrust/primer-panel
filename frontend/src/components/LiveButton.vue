<script setup lang="ts">
// A button that sends a request (DM-229, board "Кнопки: состояния"): while
// `act` goes it is inactive with a spinner -- a second press does nothing --
// then a green flash (with `done`, its words and a tick) or a red one. `act`
// fails by throwing or by giving `false` (a view that shows its error itself
// says so); `null` -- it sent nothing (it only asked first), no flash. The look of hover, press and keyboard focus is the rule of every
// `.btn` in panel.css.
import { onBeforeUnmount, ref } from 'vue'

const props = defineProps<{
  act: () => Promise<unknown>
  disabled?: boolean
  look?: 'main' | 'danger' | 'dz'
  // the words while the request goes, and after it went; none -- the label
  busy?: string
  done?: string
  testId?: string
  submit?: boolean
  // not a `.btn`: a button of its own look (the matrix' "всем")
  plain?: boolean
}>()

type Flash = 'ok' | 'err' | null

const FLASH_MS = 1500
const going = ref(false)
const flash = ref<Flash>(null)
let timer: ReturnType<typeof setTimeout> | undefined

// A second press while the request goes reaches nothing: the button is
// `disabled` then, and a disabled button gets no click.
async function press(): Promise<void> {
  going.value = true
  clearTimeout(timer)
  flash.value = null
  let result: unknown
  try {
    result = await props.act()
  } catch {
    result = false
  } finally {
    going.value = false
  }
  if (result === null) return
  flash.value = result === false ? 'err' : 'ok'
  timer = setTimeout(() => (flash.value = null), FLASH_MS)
}

onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <button
    :type="submit ? 'submit' : 'button'"
    :class="[
      plain ? '' : 'btn',
      look,
      { busy: going, 'flash-ok': flash === 'ok', 'flash-err': flash === 'err' },
    ]"
    :disabled="disabled || going"
    :aria-busy="going"
    :data-test="testId"
    :data-flash="flash ?? undefined"
    @click.prevent="press"
  >
    <span v-if="going" class="spin" aria-hidden="true"></span>
    <svg
      v-else-if="flash === 'ok' && done"
      class="tick"
      width="12"
      height="12"
      viewBox="0 0 16 16"
      aria-hidden="true"
    >
      <path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2" />
    </svg>
    <template v-if="going && busy">{{ busy }}</template>
    <template v-else-if="flash === 'ok' && done">{{ done }}</template>
    <slot v-else></slot>
  </button>
</template>
