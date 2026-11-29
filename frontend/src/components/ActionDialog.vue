<script setup lang="ts">
// The window of an action (DM-229, board "Окна действий"): its title in
// words, what happens and what does not, a choice as a list from the data --
// never a field typed blind -- and the confirmation named by the action. A
// dangerous one says what is lost and waits for the tick "I understand what I
// am doing". The window is the confirmation: what it queues goes confirmed.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Act, Text } from '../actions'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'

const props = defineProps<{
  act: Act
  offline?: boolean
  queue: (verb: string, args: Record<string, unknown>) => Promise<void>
}>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()

const dialog = computed(() => props.act.dialog)
const choice = ref<string | null>(dialog.value.choice?.initial ?? null)
const understood = ref(false)
const error = ref<unknown>(null)
const root = ref<HTMLElement | null>(null)

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

const ready = computed(
  () =>
    (!dialog.value.dangerous || understood.value) &&
    (dialog.value.choice === null || (choice.value !== null && choice.value !== '')),
)

async function go(): Promise<boolean> {
  error.value = null
  try {
    await props.queue(props.act.verb, dialog.value.args(choice.value))
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => {
  document.addEventListener('keydown', onKey)
  void nextTick(() => root.value?.querySelector<HTMLElement>('button, input')?.focus())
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
      :aria-labelledby="`dialog-${act.id}`"
      :data-test="`dialog-${act.id}`"
    >
      <h3 :id="`dialog-${act.id}`" data-test="dialog-title">{{ say(dialog.title) }}</h3>
      <div class="mb">
        <p v-for="(line, i) in dialog.lines" :key="`l${i}`" data-test="dialog-line">
          {{ say(line) }}
        </p>
        <template v-if="dialog.choice">
          <div class="lab">{{ say(dialog.choice.label) }}</div>
          <div role="radiogroup" :aria-label="say(dialog.choice.label)" data-test="choices">
            <label
              v-for="option in dialog.choice.options"
              :key="option.value"
              class="opt"
              :class="{ on: choice === option.value }"
              :data-test="`choice-${option.value}`"
            >
              <input v-model="choice" type="radio" :value="option.value" :name="`c-${act.id}`" />
              <span>{{ say(option.title) }}</span>
              <span v-if="option.hint" class="d">{{ option.hint.map(say).join(' · ') }}</span>
            </label>
          </div>
        </template>
        <p
          v-for="(line, i) in dialog.chosen ? dialog.chosen(choice) : []"
          :key="`c${i}`"
          class="danger-line"
          data-test="dialog-loss"
        >
          {{ say(line) }}
        </p>
        <p v-if="dialog.warn" class="danger-line" data-test="dialog-warn">{{ say(dialog.warn) }}</p>
        <p v-if="offline" class="mu" data-test="dialog-offline">{{ t('act.dialog.offline') }}</p>
        <label v-if="dialog.dangerous" class="chk" data-test="understand">
          <input v-model="understood" type="checkbox" />
          {{ t('act.dialog.understand') }}
        </label>
        <ApiErrorNote v-if="error" :error="error" />
      </div>
      <div class="mf">
        <button type="button" class="btn" data-test="dialog-cancel" @click="emit('close')">
          {{ t('act.dialog.cancel') }}
        </button>
        <LiveButton
          :act="go"
          :disabled="!ready"
          :look="dialog.dangerous ? 'dz' : 'main'"
          :busy="t('act.busy')"
          :done="t('act.done')"
          test-id="dialog-confirm"
        >
          {{ say(dialog.confirm(choice)) }}
        </LiveButton>
      </div>
    </div>
  </div>
</template>
