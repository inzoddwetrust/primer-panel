<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import { LINES, LOG_LINES, LOG_SINCE, SINCE, remember, remembered } from '../remembered'

// A search in the logs of the whole server (DM-312, the owner's word 14.12:
// "смотреть логи из Панели"): a text, since when, how many lines at most --
// the machine's `logs-find`. Since when and how many are the person's, the
// last they typed in this browser; no number of the Panel. The answer is the
// run's page: time, whose container, the line.
const props = defineProps<{
  queue: (verb: string, all: Record<string, unknown>[]) => Promise<void>
}>()
const { t } = useI18n()

const text = ref('')
const since = ref(remembered(LOG_SINCE))
const lines = ref(remembered(LOG_LINES))
const error = ref<unknown>(null)

const ready = computed(
  () =>
    text.value.trim() !== '' &&
    new RegExp(SINCE).test(since.value) &&
    new RegExp(LINES).test(lines.value),
)

async function search(): Promise<boolean> {
  error.value = null
  remember(LOG_SINCE, since.value)
  remember(LOG_LINES, lines.value)
  try {
    await props.queue('logs-find', [{ text: text.value, since: since.value, lines: lines.value }])
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}
</script>

<template>
  <section class="box log-search" data-test="log-search">
    <h2>{{ t('logs.search.title') }}</h2>
    <form class="row" @submit.prevent>
      <label class="grow">
        <span class="lab">{{ t('logs.search.text') }}</span>
        <input v-model="text" class="field mono" type="search" data-test="log-text" />
      </label>
      <label>
        <span class="lab">{{ t('logs.search.since') }}</span>
        <input
          v-model="since"
          class="field mono small"
          :placeholder="t('logs.search.since_hint')"
          data-test="log-since"
        />
      </label>
      <label>
        <span class="lab">{{ t('logs.search.lines') }}</span>
        <input
          v-model="lines"
          class="field mono small"
          inputmode="numeric"
          :placeholder="t('logs.search.lines_hint')"
          data-test="log-lines"
        />
      </label>
      <LiveButton look="main" :act="search" :disabled="!ready" test-id="log-go" submit>
        {{ t('logs.search.go') }}
      </LiveButton>
    </form>
    <ApiErrorNote v-if="error" :error="error" />
  </section>
</template>

<style scoped>
.log-search {
  padding: 12px 14px;
}
.row {
  display: flex;
  gap: 8px;
  align-items: flex-end;
  flex-wrap: wrap;
}
.row label {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.grow {
  flex: 1 1 240px;
}
.small {
  width: 8em;
}
</style>
