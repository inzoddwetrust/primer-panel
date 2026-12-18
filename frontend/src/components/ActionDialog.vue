<script setup lang="ts">
// The window of an action (DM-229, board "Окна действий"): its title in
// words, what happens and what does not, a choice as a list from the data --
// never a field typed blind -- and the confirmation named by the action. A
// dangerous one says what is lost and waits for the tick "I understand what I
// am doing". The window is the confirmation: what it queues goes confirmed.
// Changed by DM-238: a choice of several (check boxes, all checked at first;
// a command each), and an optional field with its pattern (a service's
// version: empty -- the machine chooses).
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Act, Text } from '../actions'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'

const props = defineProps<{
  act: Act
  offline?: boolean
  queue: (verb: string, all: Record<string, unknown>[]) => Promise<void>
}>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()

const dialog = computed(() => props.act.dialog)
const choice = ref<string | null>(dialog.value.choice?.initial ?? null)
const chosenMany = ref<string[]>(dialog.value.choice?.options.map((o) => o.value) ?? [])
const typed = ref(dialog.value.field?.initial ?? '')
// DM-323: the fields typed by name (a product command's `args`) and the
// server's name typed for a destructive one
const values = ref<Record<string, string>>(
  Object.fromEntries((dialog.value.fields ?? []).map((f) => [f.name, ''])),
)
const named = ref('')
const understood = ref(false)
const error = ref<unknown>(null)
const root = ref<HTMLElement | null>(null)

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

const typedWell = computed(() => {
  const field = dialog.value.field
  if (field === null) return true
  if (typed.value === '') return !field.required
  return new RegExp(field.pattern).test(typed.value)
})

const ready = computed(
  () =>
    (!dialog.value.dangerous || understood.value) &&
    (dialog.value.fields ?? []).every((f) => (values.value[f.name] ?? '') !== '') &&
    (dialog.value.typeName === undefined || named.value === dialog.value.typeName) &&
    typedWell.value &&
    (dialog.value.choice === null ||
      (dialog.value.many
        ? chosenMany.value.length > 0
        : choice.value !== null && choice.value !== '')),
)

async function go(): Promise<boolean> {
  error.value = null
  try {
    const all = dialog.value.many
      ? chosenMany.value.map((value) => dialog.value.args(value, typed.value, values.value))
      : [dialog.value.args(choice.value, typed.value, values.value)]
    await props.queue(props.act.verb, all)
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
          <div
            v-if="dialog.many"
            role="group"
            :aria-label="say(dialog.choice.label)"
            data-test="choices"
          >
            <label
              v-for="option in dialog.choice.options"
              :key="option.value"
              class="opt"
              :class="{ on: chosenMany.includes(option.value) }"
              :data-test="`choice-${option.value}`"
            >
              <input v-model="chosenMany" type="checkbox" :value="option.value" />
              <span>{{ say(option.title) }}</span>
              <span v-if="option.hint" class="d">{{ option.hint.map(say).join(' · ') }}</span>
            </label>
          </div>
          <div v-else role="radiogroup" :aria-label="say(dialog.choice.label)" data-test="choices">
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
        <template v-if="dialog.field">
          <label class="lab" :for="`f-${act.id}`">{{ say(dialog.field.label) }}</label>
          <input
            :id="`f-${act.id}`"
            v-model.trim="typed"
            class="field"
            inputmode="decimal"
            autocomplete="off"
            :aria-invalid="!typedWell"
            data-test="dialog-field"
          />
          <p class="mu" data-test="dialog-field-hint">{{ say(dialog.field.hint) }}</p>
        </template>
        <template v-for="f in dialog.fields ?? []" :key="f.name">
          <label class="lab" :for="`a-${act.id}-${f.name}`">{{ say(f.label) }}</label>
          <input
            :id="`a-${act.id}-${f.name}`"
            v-model="values[f.name]"
            class="field mono"
            autocomplete="off"
            spellcheck="false"
            :data-test="`dialog-arg-${f.name}`"
          />
        </template>
        <template v-if="dialog.typeName !== undefined">
          <label class="lab" :for="`n-${act.id}`">{{
            t('act.dialog.type_name', { name: dialog.typeName })
          }}</label>
          <input
            :id="`n-${act.id}`"
            v-model="named"
            class="field"
            autocomplete="off"
            :aria-invalid="named !== '' && named !== dialog.typeName"
            data-test="dialog-name"
          />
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
          {{ say(dialog.confirm(choice, typed)) }}
        </LiveButton>
      </div>
    </div>
  </div>
</template>
