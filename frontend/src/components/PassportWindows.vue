<script setup lang="ts">
// The windows of a passport's key (moved by DM-328 from the passport's page
// with its edits; DM-323: a window in the middle of the screen): a field, a
// new parameter, a secret, and "remove" of a key the version does not read.
// DM-328 (the letter of 20.12): a secret whose value is a JSON object opens as
// its rows -- a key added, replaced or removed alone, each saved at once, the
// JSON built by the Panel from the value read, every other key as it was; the
// whole text stays one click away, and a text that is no JSON object is
// warned of, large -- never refused (the owner's word: no brakes). Changed by
// DM-328's fix: a parameter alike -- the same rows (`DictRows.vue`).
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import ConfirmBox from './ConfirmBox.vue'
import DictRows from './DictRows.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import { usePassportEdit } from '../passportEdit'
import { spaced, type Field } from '../passport'
import { dictOf } from '../secretDict'
import { enterIn, typedIn } from '../secretValue'

const edit = usePassportEdit()
const { t } = useI18n()
const { editing, secret, param, removing, busy } = edit

// changed by DM-344 (the owner's word 21.12): a key as the passport names it
function word(field: Field): string {
  return field.path.join('.')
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
  },
)

function saveDict(value: string): Promise<boolean> {
  const found = secret.value
  if (!found) return Promise.resolve(false)
  return edit.putSecret(found.stack, found.key, value)
}

function openWhole(): void {
  const found = secret.value
  if (!found) return
  whole.value = true
  if (found.value === '' && dict.value !== null) {
    edit.typed(JSON.stringify(dict.value, null, 2))
  }
}

// the text typed for a dictionary is no JSON object: said large, kept
const notObject = computed(() => {
  const found = secret.value
  return dict.value !== null && found !== null && found.value !== '' && dictOf(found.value) === null
})

// --- DM-328 fix: the dictionary of a parameter, the same rows -- of a field
// whose value is a string of a JSON object (a parameter: the passport's other
// strings are names, domains, refs -- the machine's loader takes no object)
const fieldNow = computed(() => {
  const found = editing.value
  if (!found) return null
  const value = edit.valueOfField(found.path)
  return typeof value === 'string' ? value : null
})
const fieldDict = computed(() => dictOf(fieldNow.value))
const fieldWhole = ref(false)
watch(
  () => editing.value?.path.join('.'),
  () => {
    fieldWhole.value = false
  },
)

function saveFieldDict(value: string): Promise<boolean> {
  const found = editing.value
  if (!found) return Promise.resolve(false)
  return edit.putField(found.path, value)
}

const fieldNotObject = computed(() => {
  const found = editing.value
  return fieldDict.value !== null && found !== null && dictOf(found.text) === null
})
</script>

<template>
  <DictRows
    v-if="editing && fieldDict !== null && fieldNow !== null && !fieldWhole"
    :value="fieldNow"
    :save="saveFieldDict"
    :busy="busy"
    :error="edit.error.value"
    :title="word({ path: editing.path, value: null })"
    window-id="field-window"
    test-id="field-dict"
    @whole="fieldWhole = true"
    @close="editing = null"
  />
  <ModalWindow
    v-else-if="editing"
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
        <p
          v-if="fieldNotObject"
          class="hint-note err big-warn"
          role="alert"
          data-test="dict-not-object"
        >
          <b>{{ t('passport.dict.not_object') }}</b>
        </p>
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
  <!-- DM-328: a dictionary, a row a key -->
  <DictRows
    v-if="secret && dict !== null && current !== null && !whole"
    :value="current"
    :save="saveDict"
    :busy="busy"
    :error="edit.error.value"
    :title="secretTitle"
    window-id="secret-window"
    test-id="secret-dict"
    @whole="openWhole"
    @close="secret = null"
  />
  <ModalWindow
    v-else-if="secret"
    :title="secretTitle"
    test-id="secret-window"
    @close="secret = null"
  >
    <form data-test="secret-form" @submit.prevent="edit.saveSecret">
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
        <!-- changed by DM-244, the customer's comfort: plain text while typed;
             changed by DM-235: one line that grows -- a key keeps its lines -->
        <textarea
          v-else
          class="field mono secret-value"
          rows="1"
          :value="secret.value"
          autocomplete="off"
          spellcheck="false"
          data-test="secret-value"
          @input="edit.typed(typedIn($event))"
          @keydown.enter="enterIn"
        ></textarea>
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
  font-size: 13px;
}
</style>
