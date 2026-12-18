<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import { codeText } from '../codes'

// "Сменить роль" (DM-252, the owner's alone): test <-> prod, the passport with
// it; the machine's loader decides -- a refusal is said by its rules.

const props = defineProps<{ serverId: string; role: string; base: number }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const { t, locale } = useI18n()
const api = useApi()

const to = computed(() => (props.role === 'prod' ? 'test' : 'prod'))
const error = ref<unknown>(null)

// The rules a refusal names ("<path> [<code>]"), in the machine's words.
const rules = computed(() => {
  const failure = error.value
  if (!(failure instanceof ApiError) || failure.errorClass !== 'invalid') return []
  return [...failure.message.matchAll(/([\w.]+) \[([\w.-]+)\]/g)].map(
    ([, path, code]) => codeText(locale.value, 'passport/' + code, { path }) ?? `${path} [${code}]`,
  )
})

async function change(): Promise<boolean> {
  error.value = null
  try {
    await api.post(apiPath`/api/v1/servers/${props.serverId}/role`, {
      role: to.value,
      base: props.base,
    })
    emit('changed')
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}
</script>

<template>
  <!-- changed by DM-323: a window in the middle of the screen -->
  <ModalWindow :title="t('role.title')" test-id="role-box" @close="emit('close')">
    <div class="mb role">
      <p data-test="role-from-to">
        {{ t('role.from_to', { from: t(`w.role.${role}`), to: t(`w.role.${to}`) }) }}
      </p>
      <p class="mu">{{ t(`role.means_${to}`) }}</p>
      <ul v-if="rules.length" class="err" data-test="role-rules">
        <li v-for="rule in rules" :key="rule">{{ rule }}</li>
      </ul>
      <ApiErrorNote v-else-if="error" :error="error" />
    </div>
    <div class="mf">
      <LiveButton look="main" :act="change" :busy="t('live.saving')" test-id="role-go">{{
        t('role.go')
      }}</LiveButton>
      <button type="button" class="btn" data-test="role-cancel" @click="emit('close')">
        {{ t('common.cancel') }}
      </button>
    </div>
  </ModalWindow>
</template>
