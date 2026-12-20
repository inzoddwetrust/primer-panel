<script setup lang="ts">
// The windows of a passport's key (moved by DM-328 from the passport's page
// with its edits; DM-323: a window in the middle of the screen): a field, a
// new parameter, a secret, and "remove" of a key the version does not read.
// DM-328 (the letter of 20.12): a secret whose value is a JSON object opens as
// its rows -- a key added, replaced or removed alone, each saved at once, the
// JSON built by the Panel from the value read, every other key as it was; the
// whole text stays one click away, and a text that is no JSON object is
// warned of, large -- never refused (the owner's word: no brakes).
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import ConfirmBox from './ConfirmBox.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import { usePassportEdit } from '../passportEdit'
import { spaced, type Field } from '../passport'
import { dictOf, rowText, rowValue, withEntry, withoutEntry } from '../secretDict'

const edit = usePassportEdit()
const { t, te } = useI18n()
const { editing, secret, param, removing, busy } = edit

// A path as a key of the texts: vue-i18n reads a dot as a level.
function word(field: Field): string {
  const key = `passport.f.${field.path.join('_')}`
  return te(key) ? t(key) : field.path.join('.')
}

const secretTitle = computed(() => {
  const found = secret.value
  if (!found) return ''
  if (found.tls !== null) return t(`passport.tls.${found.tls}`)
  return found.known ? `${found.stack}.${found.key}` : t('passport.new_secret')
})

// --- DM-328: the dictionary of a secret ---------------------------------------
const current = computed(() => {
  const found = secret.value
  if (!found || !found.known || found.tls !== null) return null
  return edit.valueOfSecret(found.stack, found.key)
})
const dict = computed(() => dictOf(current.value))
// the rows first, for a dictionary; the whole text on asking
const whole = ref(false)
watch(
  () => secret.value?.key,
  () => {
    whole.value = false
    row.value = null
  },
)

interface RowEdit {
  key: string
  text: string
  added: boolean
}
const row = ref<RowEdit | null>(null)
const rowTaken = computed(() => {
  const found = row.value
  return found !== null && found.added && dict.value !== null && found.key in dict.value
})
const rowReady = computed(
  () => row.value !== null && row.value.key.trim() !== '' && !rowTaken.value,
)

function startRow(key: string | null): void {
  edit.error.value = null
  row.value =
    key === null
      ? { key: '', text: '', added: true }
      : { key, text: rowText(dict.value?.[key]), added: false }
}

async function saveRow(): Promise<boolean> {
  const found = secret.value
  const form = row.value
  if (!found || !form || !rowReady.value || current.value === null) return false
  const key = form.key.trim()
  const value = withEntry(current.value, key, rowValue(form.text, dict.value?.[key]))
  const ok = await edit.putSecret(found.stack, found.key, value)
  if (ok) row.value = null
  return ok
}

async function removeRow(key: string): Promise<boolean> {
  const found = secret.value
  if (!found || current.value === null) return false
  return edit.putSecret(found.stack, found.key, withoutEntry(current.value, key))
}

function openWhole(): void {
  const found = secret.value
  if (!found) return
  whole.value = true
  row.value = null
  if (found.value === '' && dict.value !== null) {
    edit.typed(JSON.stringify(dict.value, null, 2))
  }
}

// the text typed for a dictionary is no JSON object: said large, kept
const notObject = computed(() => {
  const found = secret.value
  return dict.value !== null && found !== null && found.value !== '' && dictOf(found.value) === null
})
const rows = computed(() => Object.entries(dict.value ?? {}))
</script>

<template>
  <ModalWindow
    v-if="editing"
    :title="word({ path: editing.path, value: null })"
    test-id="field-window"
    @close="editing = null"
  >
    <form data-test="field-form" @submit.prevent="edit.saveField">
      <div class="mb">
        <p class="mu">{{ t('passport.editing') }}</p>
        <label v-if="editing.kind === 'boolean'" class="opt">
          <input v-model="editing.checked" type="checkbox" data-test="field-checked" />
          {{ editing.checked ? t('passport.on') : t('passport.off') }}
        </label>
        <textarea
          v-else-if="editing.kind === 'json'"
          v-model="editing.text"
          class="field"
          data-test="field-json"
        ></textarea>
        <input
          v-else
          v-model="editing.text"
          class="field"
          :type="editing.kind === 'number' ? 'number' : 'text'"
          data-test="field-text"
        />
        <ApiErrorNote v-if="edit.error.value" :error="edit.error.value" />
        <LiveButton v-if="edit.error.value" :act="edit.load" test-id="reread">{{
          t('passport.reread')
        }}</LiveButton>
      </div>
      <div class="mf">
        <LiveButton look="main" :act="edit.saveField" :disabled="busy" test-id="field-save">
          {{ t('common.save') }}
        </LiveButton>
        <button type="button" class="btn" data-test="field-cancel" @click="editing = null">
          {{ t('common.cancel') }}
        </button>
      </div>
    </form>
  </ModalWindow>

  <ModalWindow
    v-if="param"
    :title="t('passport.new_param')"
    test-id="param-window"
    @close="param = null"
  >
    <form data-test="param-form" @submit.prevent="edit.saveParam">
      <div class="mb">
        <p v-if="param.fixed" data-test="param-fixed">
          <code>{{ edit.paramPath.value.join('.') }}</code>
        </p>
        <template v-else>
          <div class="lab">{{ t('passport.stack') }}</div>
          <p v-if="param.stackFixed" data-test="param-stack-fixed">
            <code>{{ param.stack }}</code>
          </p>
          <template v-else>
            <select
              v-model="param.stack"
              class="field"
              :aria-label="t('passport.stack')"
              data-test="param-stack"
            >
              <option v-for="stack in edit.stacks.value" :key="stack" :value="stack">
                {{ stack }}
              </option>
              <option value="">{{ t('passport.stack_other') }}</option>
            </select>
            <input
              v-if="param.stack === ''"
              v-model="param.other"
              class="field"
              type="text"
              :placeholder="t('passport.stack')"
              data-test="param-stack-other"
            />
          </template>
          <div class="lab">{{ t('passport.key') }}</div>
          <input
            v-model="param.key"
            class="field mono"
            type="text"
            :placeholder="t('passport.key')"
            data-test="param-key"
          />
        </template>
        <div class="lab">{{ t('passport.param_value') }}</div>
        <input
          v-model="param.value"
          class="field mono"
          type="text"
          autocomplete="off"
          spellcheck="false"
          :placeholder="t('passport.param_value')"
          data-test="param-value"
        />
        <p v-if="edit.paramTaken.value" class="err" data-test="param-taken">
          {{ t('passport.param_taken', { path: edit.paramPath.value.join('.') }) }}
        </p>
        <ul v-if="edit.paramRules.value.length" class="err" data-test="param-rules">
          <li v-for="rule in edit.paramRules.value" :key="rule">{{ rule }}</li>
        </ul>
        <ApiErrorNote v-else-if="edit.paramError.value" :error="edit.paramError.value" />
      </div>
      <div class="mf">
        <LiveButton
          look="main"
          :act="edit.saveParam"
          :disabled="busy || !edit.paramReady.value"
          :busy="t('live.saving')"
          test-id="param-save"
        >
          {{ t('common.save') }}
        </LiveButton>
        <button type="button" class="btn" data-test="param-cancel" @click="param = null">
          {{ t('common.cancel') }}
        </button>
      </div>
    </form>
  </ModalWindow>

  <!-- a value with a space, a tab or a line break inside is kept and warned of -->
  <ModalWindow v-if="secret" :title="secretTitle" test-id="secret-window" @close="secret = null">
    <!-- DM-328: a dictionary, a row a key -->
    <div v-if="dict !== null && !whole" class="mb" data-test="secret-dict">
      <p class="mu">{{ t('passport.dict.lead') }}</p>
      <div v-for="[key, value] in rows" :key="key" class="f" :data-test="`dict-row-${key}`">
        <code class="k">{{ key }}</code>
        <span class="sec">
          <span class="val mono" data-test="dict-value">{{ rowText(value) }}</span>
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
        <div class="lab">{{ t('passport.secret_value') }}</div>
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
      <ApiErrorNote v-if="edit.error.value" :error="edit.error.value" />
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
        <button type="button" class="btn" data-test="dict-whole" @click="openWhole">
          {{ t('passport.dict.whole') }}
        </button>
        <button type="button" class="btn" data-test="secret-cancel" @click="secret = null">
          {{ t('common.close') }}
        </button>
      </div>
    </div>
    <form v-else data-test="secret-form" @submit.prevent="edit.saveSecret">
      <div class="mb">
        <template v-if="!secret.known">
          <div class="lab">{{ t('passport.stack') }}</div>
          <input
            v-model="secret.stack"
            class="field mono"
            type="text"
            :placeholder="t('passport.stack')"
            data-test="stack"
          />
          <div class="lab">{{ t('passport.key') }}</div>
          <input
            v-model="secret.key"
            class="field mono"
            type="text"
            :placeholder="t('passport.key')"
            data-test="key"
          />
        </template>
        <div class="lab">{{ t('passport.secret_value') }}</div>
        <textarea
          v-if="secret.tls || dict !== null"
          class="field mono"
          :value="secret.value"
          autocomplete="off"
          spellcheck="false"
          data-test="secret-value"
          @input="edit.typed(($event.target as HTMLTextAreaElement).value)"
        ></textarea>
        <!-- changed by DM-244, the customer's comfort: plain text while typed -->
        <input
          v-else
          class="field mono"
          :value="secret.value"
          type="text"
          autocomplete="off"
          spellcheck="false"
          data-test="secret-value"
          @input="edit.typed(($event.target as HTMLInputElement).value)"
        />
        <p v-if="notObject" class="hint-note err big-warn" role="alert" data-test="dict-not-object">
          <b>{{ t('passport.dict.not_object') }}</b>
        </p>
        <p
          v-if="secret.tls === null && dict === null && spaced(secret.value)"
          class="note warn"
          data-test="spaced"
        >
          {{ t('passport.spaced') }}
        </p>
        <ApiErrorNote v-if="edit.error.value" :error="edit.error.value" />
      </div>
      <div class="mf">
        <LiveButton
          look="main"
          :act="edit.saveSecret"
          :disabled="busy || secret.value === ''"
          :busy="t('live.saving')"
          test-id="secret-save"
        >
          {{ t('common.save') }}
        </LiveButton>
        <button type="button" class="btn" data-test="secret-cancel" @click="secret = null">
          {{ t('common.cancel') }}
        </button>
      </div>
    </form>
  </ModalWindow>

  <ConfirmBox
    v-if="removing"
    :title="t('passport.declared.remove')"
    :message="t('passport.declared.remove_sure', { path: removing.path })"
    :act="edit.remove"
    @cancel="removing = null"
  />
</template>

<style scoped>
.big-warn {
  font-size: 15px;
}
.dict-row {
  margin-top: 12px;
}
</style>
