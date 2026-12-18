<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'

// "Серверы" -> "Обновить из GitHub <name>" (DM-246, the board "Паспорт:
// в базе Панели, копия"): every server whose passport the person may edit,
// against its copy in GitHub -- how many changes; the marked ones replaced,
// each on the version it was compared with. A server's changes themselves are
// its passport's own window ("показать").

interface Row {
  id: string
  name: string
  base: number | null
  changes: number | null
  same: boolean
  said: string | null
}

const props = defineProps<{ store: string }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const api = useApi()

const rows = ref<Row[] | null>(null)
const marked = ref<Record<string, boolean>>({})
const error = ref<unknown>(null)

const chosen = computed(() =>
  (rows.value ?? []).filter((row) => marked.value[row.id] && !row.same && row.changes),
)

async function compare(): Promise<void> {
  error.value = null
  try {
    rows.value = await api.long<Row[]>('GET', '/api/v1/passports/store')
    marked.value = Object.fromEntries(
      rows.value.filter((row) => !row.same && row.changes).map((row) => [row.id, true]),
    )
  } catch (failure: unknown) {
    error.value = failure
  }
}

async function take(): Promise<boolean> {
  error.value = null
  try {
    await api.long('POST', '/api/v1/passports/store', {
      servers: chosen.value.map((row) => ({ id: row.id, base: row.base })),
    })
    emit('close')
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

onMounted(() => void compare())
</script>

<template>
  <!-- changed by DM-323: a window in the middle of the screen -->
  <ModalWindow
    :title="t('fleet.store_every', { store: props.store })"
    test-id="store-every"
    @close="emit('close')"
  >
    <div class="mb every">
      <p v-if="rows === null && !error" class="mu">
        <span class="spin small"></span> {{ t('passport.store_reading') }}
      </p>
      <div v-else-if="rows" class="scroll">
        <table class="diff">
          <thead>
            <tr>
              <th></th>
              <th>{{ t('fleet.store_server') }}</th>
              <th>{{ t('fleet.store_changes') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id" :data-test="`store-row-${row.name}`">
              <td>
                <input
                  v-if="!row.same && row.changes"
                  v-model="marked[row.id]"
                  type="checkbox"
                  :aria-label="row.name"
                />
              </td>
              <td>{{ row.name }}</td>
              <td>
                <template v-if="row.same">{{ t('fleet.store_same') }}</template>
                <template v-else-if="row.changes === null"
                  ><span class="err">{{ row.said }}</span></template
                >
                <template v-else>
                  {{ row.changes }} ·
                  <RouterLink :to="{ name: 'passport', params: { serverId: row.id } }">{{
                    t('fleet.store_show')
                  }}</RouterLink>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <LiveButton
        look="main"
        :act="take"
        :disabled="!chosen.length"
        :busy="t('live.saving')"
        test-id="store-every-take"
      >
        {{ t('fleet.store_take', { n: chosen.length }) }}
      </LiveButton>
      <button type="button" class="btn" data-test="store-every-close" @click="emit('close')">
        {{ t('common.cancel') }}
      </button>
    </div>
  </ModalWindow>
</template>

<style scoped>
.small {
  width: 12px;
  height: 12px;
}
</style>
