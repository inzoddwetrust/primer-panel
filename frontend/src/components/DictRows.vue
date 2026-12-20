<script setup lang="ts">
// A value that is a JSON object, as its rows (DM-328; its fix: a secret's and
// a parameter's alike, one logic): a key added, replaced or removed alone,
// each saved at once by `save` with the JSON the Panel builds from `value` --
// every other key as it was, in its order (`src/secretDict.ts`); "the whole
// text" -- the window's own input (`whole`). A window of its own, in place of
// the key's (DM-323: every input in a window).
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import { dictOf, rowText, rowValue, withEntry, withoutEntry } from '../secretDict'

const props = defineProps<{
  value: string
  save: (value: string) => Promise<boolean>
  busy: boolean
  error: unknown
  testId: string
  title: string
  windowId: string
}>()
const emit = defineEmits<{ whole: []; close: [] }>()
const { t } = useI18n()

const dict = computed(() => dictOf(props.value) ?? {})
const rows = computed(() => Object.entries(dict.value))

interface RowEdit {
  key: string
  text: string
  added: boolean
}
const row = ref<RowEdit | null>(null)
watch(
  () => props.value,
  () => {
    row.value = null
  },
)
const rowTaken = computed(() => {
  const found = row.value
  return found !== null && found.added && found.key.trim() in dict.value
})
const rowReady = computed(
  () => row.value !== null && row.value.key.trim() !== '' && !rowTaken.value,
)

function startRow(key: string | null): void {
  row.value =
    key === null
      ? { key: '', text: '', added: true }
      : { key, text: rowText(dict.value[key]), added: false }
}

async function saveRow(): Promise<boolean> {
  const form = row.value
  if (!form || !rowReady.value) return false
  const key = form.key.trim()
  const ok = await props.save(withEntry(props.value, key, rowValue(form.text, dict.value[key])))
  if (ok) row.value = null
  return ok
}

function removeRow(key: string): Promise<boolean> {
  return props.save(withoutEntry(props.value, key))
}
</script>

<template>
  <ModalWindow :title="title" :test-id="windowId" @close="emit('close')">
    <div class="mb" :data-test="testId">
      <p class="mu">{{ t('passport.dict.lead') }}</p>
      <div v-for="[key, item] in rows" :key="key" class="f" :data-test="`dict-row-${key}`">
        <code class="k">{{ key }}</code>
        <span class="sec">
          <span class="val mono" data-test="dict-value">{{ rowText(item) }}</span>
          <button
            type="button"
            class="btn"
            :data-test="`dict-replace-${key}`"
            @click="startRow(key)"
          >
            {{ t('passport.dict.replace') }}
          </button>
          <LiveButton
            look="danger"
            :act="() => removeRow(key)"
            :disabled="busy"
            :test-id="`dict-remove-${key}`"
            >{{ t('passport.dict.remove') }}</LiveButton
          >
        </span>
      </div>
      <p v-if="rows.length === 0" class="empty" data-test="dict-empty">
        {{ t('passport.dict.empty') }}
      </p>
      <form v-if="row" class="dict-row" data-test="dict-form" @submit.prevent="saveRow">
        <div class="lab">{{ t('passport.key') }}</div>
        <input
          v-if="row.added"
          v-model="row.key"
          class="field mono"
          type="text"
          :placeholder="t('passport.key')"
          data-test="dict-key"
        />
        <p v-else>
          <code>{{ row.key }}</code>
        </p>
        <div class="lab">{{ t('passport.dict.value') }}</div>
        <input
          v-model="row.text"
          class="field mono"
          type="text"
          autocomplete="off"
          spellcheck="false"
          data-test="dict-text"
        />
        <p v-if="rowTaken" class="err" data-test="dict-taken">
          {{ t('passport.dict.taken', { key: row.key }) }}
        </p>
        <div class="grp">
          <LiveButton
            look="main"
            :act="saveRow"
            :disabled="busy || !rowReady"
            :busy="t('live.saving')"
            test-id="dict-save"
            >{{ t('common.save') }}</LiveButton
          >
          <button type="button" class="btn" data-test="dict-cancel" @click="row = null">
            {{ t('common.cancel') }}
          </button>
        </div>
      </form>
      <ApiErrorNote v-if="error" :error="error" />
      <div class="mf">
        <button
          v-if="!row"
          type="button"
          class="btn main"
          data-test="dict-add"
          @click="startRow(null)"
        >
          {{ t('passport.dict.add') }}
        </button>
        <button type="button" class="btn" data-test="dict-whole" @click="emit('whole')">
          {{ t('passport.dict.whole') }}
        </button>
        <button type="button" class="btn" data-test="dict-close" @click="emit('close')">
          {{ t('common.close') }}
        </button>
      </div>
    </div>
  </ModalWindow>
</template>

<style scoped>
.dict-row {
  margin-top: 12px;
}
</style>
