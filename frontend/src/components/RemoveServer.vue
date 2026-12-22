<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// "Удалить сервер" (DM-252, the owner's word -- the mock-up said in words):
// only from the Panel, or destroy --all on the server first and then the
// Panel removes it by the run's green verdict. The passport stays in GitHub
// as its history; the machine's agent outlives both -- said, until the
// machine can take itself off a server.

const props = defineProps<{ serverId: string; name: string; store: string }>()
const emit = defineEmits<{ close: []; queued: [] }>()
const { t } = useI18n()
const api = useApi()
const router = useRouter()

const how = ref<'panel' | 'destroy'>('panel')
const sure = ref(false)
const error = ref<unknown>(null)

async function remove(): Promise<boolean> {
  error.value = null
  try {
    await api.request('DELETE', apiPath`/api/v1/servers/${props.serverId}`, {
      how: how.value,
      confirmed: sure.value,
    })
    if (how.value === 'panel') await router.push({ name: 'fleet' })
    else emit('queued')
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}
</script>

<template>
  <!-- changed by DM-323: a window in the middle of the screen -->
  <ModalWindow :title="t('remove.title', { name })" test-id="remove-box" @close="emit('close')">
    <div class="mb remove">
      <label class="choice">
        <input v-model="how" type="radio" value="panel" data-test="remove-panel" />
        <span>{{ t('remove.panel') }}</span>
      </label>
      <label class="choice">
        <input v-model="how" type="radio" value="destroy" data-test="remove-destroy" />
        <span>{{ t('remove.destroy') }}</span>
      </label>
      <p class="mu small">{{ t('remove.history', { store }) }}</p>
      <p class="mu small" data-test="remove-agent">{{ t('remove.agent') }}</p>
      <label class="choice">
        <input v-model="sure" type="checkbox" data-test="remove-sure" />
        <span>{{ t('remove.sure') }}</span>
      </label>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <LiveButton
        look="danger"
        :act="remove"
        :disabled="!sure"
        :busy="t('live.saving')"
        test-id="remove-go"
        >{{ t('remove.go') }}</LiveButton
      >
      <button type="button" class="btn" data-test="remove-cancel" @click="emit('close')">
        {{ t('common.cancel') }}
      </button>
    </div>
  </ModalWindow>
</template>

<style scoped>
.choice {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.small {
  font-size: 12px;
}
</style>
