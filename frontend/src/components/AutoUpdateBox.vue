<script setup lang="ts">
// Changed by FIX DM-344: the card of the approved mock-up -- the branch and
// the hour in one phrase, how the last one went, "Update now", and the
// address with its token behind one link.
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import ConfirmBox from './ConfirmBox.vue'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// "Auto-update" of a test server (DM-325): the token of the
// address "update now" -- in the open (the owner's word 0.3), "Copy", "New",
// "Revoke" --, the branch it updates to, the daily time, the address and a
// call of it. The time is the person's own clock here; the Panel keeps UTC.
// Who may change it: the person the API gives `update` of the server.
const props = defineProps<{ serverId: string; editable: boolean; branch: string | null }>()
const { t } = useI18n()
const api = useApi()

interface Answer {
  state: 'none' | 'running' | 'done' | 'failed'
  reason: { code: string; step: string | null; words: string } | null
  commit: string | null
  run_url: string | null
  // DM-325's fix: the update's command -- one address from queue to verdict
  id?: string | null
}
interface Block {
  token: string
  branch: string
  daily_at: string | null
  address: string
  last: Answer
}

const block = ref<Block | null>(null)
const loaded = ref(false)
const error = ref<unknown>(null)
const editing = ref(false)
const form = ref({ branch: '', daily: true, at: '06:00' })
const asking = ref<'new' | 'revoke' | null>(null)
// FIX DM-344 (the mock-up): the address, the token and a call -- for
// developers, in a window of their own
const forDevelopers = ref(false)
const emit = defineEmits<{ now: [] }>()

const base = () => apiPath`/api/v1/servers/${props.serverId}/auto-update`

// "06:00" of the person's clock -> UTC, and back, on today's date
function toUtc(local: string): string {
  const [hours = 0, minutes = 0] = local.split(':').map(Number)
  const at = new Date()
  at.setHours(hours, minutes, 0, 0)
  return `${String(at.getUTCHours()).padStart(2, '0')}:${String(at.getUTCMinutes()).padStart(2, '0')}`
}
function toLocal(utc: string): string {
  const [hours = 0, minutes = 0] = utc.split(':').map(Number)
  const at = new Date()
  at.setUTCHours(hours, minutes, 0, 0)
  return `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
}

const example = computed(() =>
  block.value
    ? `curl -X POST -H "Authorization: Bearer ${block.value.token}" ${block.value.address}`
    : '',
)

async function load(): Promise<void> {
  error.value = null
  try {
    block.value = await api.get<Block | null>(base())
  } catch (failure: unknown) {
    // a server not seen is the head's to say (as the card's other parts)
    if (!(failure instanceof ApiError && failure.status === 404)) error.value = failure
  }
  loaded.value = true
}
onMounted(() => void load())

function edit(): void {
  const found = block.value
  form.value = {
    branch: found?.branch ?? props.branch ?? '',
    daily: found ? found.daily_at !== null : true,
    at: found?.daily_at ? toLocal(found.daily_at) : '06:00',
  }
  error.value = null
  editing.value = true
}

async function save(): Promise<boolean> {
  error.value = null
  try {
    block.value = await api.put<Block>(base(), {
      branch: form.value.branch.trim(),
      daily_at: form.value.daily ? toUtc(form.value.at) : null,
    })
    editing.value = false
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

async function renew(): Promise<boolean> {
  try {
    block.value = await api.post<Block>(
      apiPath`/api/v1/servers/${props.serverId}/auto-update/token`,
      {},
    )
    asking.value = null
    return true
  } catch (failure: unknown) {
    error.value = failure
    asking.value = null
    return false
  }
}

async function revoke(): Promise<boolean> {
  try {
    await api.request<void>('DELETE', base())
    block.value = null
    asking.value = null
    return true
  } catch (failure: unknown) {
    error.value = failure
    asking.value = null
    return false
  }
}
</script>

<template>
  <section v-if="loaded && (block || editable)" class="box auto" data-test="auto-update">
    <h2>{{ t('auto.title') }}</h2>
    <template v-if="block">
      <p class="quiet" data-test="auto-follows">
        <i18n-t :keypath="block.daily_at ? 'auto.follows_daily' : 'auto.follows'" scope="global">
          <template #branch
            ><b data-test="auto-branch">{{ block.branch }}</b></template
          >
          <template #at
            ><span data-test="auto-daily">{{
              block.daily_at ? toLocal(block.daily_at) : ''
            }}</span></template
          >
        </i18n-t>
      </p>
      <p
        :class="block.last.state === 'failed' ? 'say-bad' : 'say-ok'"
        class="last"
        data-test="auto-last"
      >
        {{ t('auto.last_is', { state: t(`auto.state.${block.last.state}`) }) }}
        <code v-if="block.last.commit"> · {{ block.last.commit.slice(0, 7) }}</code>
        <template v-if="block.last.run_url">
          · <a :href="block.last.run_url">{{ t('auto.open') }}</a></template
        >
      </p>
      <p v-if="block.last.reason" class="txt" data-test="auto-reason">
        {{ block.last.reason.words }}
      </p>
      <button
        v-if="editable"
        type="button"
        class="btn md main"
        data-test="auto-now"
        @click="emit('now')"
      >
        {{ t('auto.now') }}
      </button>
      <button type="button" class="lk" data-test="auto-developers" @click="forDevelopers = true">
        {{ t('auto.developers') }}
      </button>
    </template>
    <template v-else>
      <p class="txt">{{ t('auto.lead') }}</p>
      <button type="button" class="btn md main" data-test="auto-setup" @click="edit">
        {{ t('auto.setup') }}
      </button>
    </template>
    <ApiErrorNote v-if="error && !editing" :error="error" />

    <ModalWindow
      v-if="forDevelopers && block"
      :title="t('auto.developers')"
      test-id="auto-developers-window"
      @close="forDevelopers = false"
    >
      <div class="mb">
        <p class="fine">{{ t('auto.lead') }}</p>
        <span class="lab">{{ t('auto.address') }}</span>
        <code data-test="auto-address">POST {{ block.address }}</code>
        <span class="lab">{{ t('auto.token') }}</span>
        <span class="sec">
          <code data-test="auto-token">{{ block.token }}</code>
          <CopyButton :text="block.token" test-id="auto-copy" />
        </span>
        <span class="lab">{{ t('auto.example') }}</span>
        <span class="sec">
          <code class="example" data-test="auto-example">{{ example }}</code>
          <CopyButton :text="example" test-id="auto-copy-example" />
        </span>
      </div>
      <div v-if="editable" class="mf">
        <button type="button" class="btn danger" data-test="auto-revoke" @click="asking = 'revoke'">
          {{ t('auto.revoke') }}
        </button>
        <button type="button" class="btn" data-test="auto-new" @click="asking = 'new'">
          {{ t('auto.new') }}
        </button>
        <button type="button" class="btn" data-test="auto-edit" @click="edit">
          {{ t('auto.change') }}
        </button>
      </div>
    </ModalWindow>

    <ModalWindow
      v-if="editing"
      :title="t('auto.title')"
      test-id="auto-window"
      @close="editing = false"
    >
      <form data-test="auto-form" @submit.prevent="save">
        <div class="mb">
          <span class="lab">{{ t('auto.branch') }}</span>
          <input
            v-model="form.branch"
            class="field mono"
            autocomplete="off"
            spellcheck="false"
            data-test="auto-branch-field"
          />
          <label class="chk">
            <input v-model="form.daily" type="checkbox" data-test="auto-daily-on" />
            {{ t('auto.daily_on') }}
          </label>
          <input
            v-if="form.daily"
            v-model="form.at"
            class="field"
            type="time"
            data-test="auto-at"
          />
          <ApiErrorNote v-if="error" :error="error" />
        </div>
        <div class="mf">
          <button type="button" class="btn" @click="editing = false">
            {{ t('common.cancel') }}
          </button>
          <LiveButton
            look="main"
            :act="save"
            :disabled="form.branch.trim() === ''"
            test-id="auto-save"
          >
            {{ t('common.save') }}
          </LiveButton>
        </div>
      </form>
    </ModalWindow>
    <ConfirmBox
      v-if="asking === 'new'"
      :title="t('auto.new')"
      :message="t('auto.new_sure')"
      :act="renew"
      @cancel="asking = null"
    />
    <ConfirmBox
      v-if="asking === 'revoke'"
      :title="t('auto.revoke')"
      :message="t('auto.revoke_sure')"
      :act="revoke"
      @cancel="asking = null"
    />
  </section>
</template>

<style scoped>
.example {
  white-space: pre-wrap;
  word-break: break-all;
}
.auto .last code {
  font-size: 12px;
}
</style>
