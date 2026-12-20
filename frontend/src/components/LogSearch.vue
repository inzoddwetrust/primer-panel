<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import { LINES, LOG_LINES, LOG_SINCE, SINCE, remember, remembered } from '../remembered'

// A search in the logs of the whole server (DM-312, the owner's word 14.12:
// "смотреть логи из Панели"): a text, since when, how many lines at most --
// the machine's `logs-find`. Since when and how many are the person's, the
// last they typed in this browser; no number of the Panel. The answer is the
// run's page: time, whose container, the line.
//
// Changed by DM-312 (reopened 16.12, the machine's DM-322): the text is a
// pattern, as `grep -E` takes it -- a wrong one is the machine's refusal on
// the screen; the containers, `<entry>:<service>` (the machine's form,
// v0.1.28), one, several or all (none chosen); "≡" of a container opens the
// search in it (`asked`); changed by DM-328: a card's search -- in its
// containers.
const props = defineProps<{
  queue: (verb: string, all: Record<string, unknown>[]) => Promise<void>
  containers?: string[]
  asked?: { containers: string[]; at: number } | null
}>()
const { t } = useI18n()

// a pattern, shown as a hint: a parameter, the texts take no `|` of their own
const EXAMPLE = 'error|timeout'
const text = ref('')
const since = ref(remembered(LOG_SINCE))
const lines = ref(remembered(LOG_LINES))
const error = ref<unknown>(null)
// DM-323: the search is typed in a window (the owner's word: every input)
const open = ref(false)
const chosen = ref<string[]>([])

watch(
  () => props.asked,
  (asked) => {
    if (!asked) return
    chosen.value = [...asked.containers]
    error.value = null
    open.value = true
  },
)

function start(): void {
  chosen.value = []
  error.value = null
  open.value = true
}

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
    await props.queue('logs-find', [
      {
        pattern: text.value,
        since: since.value,
        lines: lines.value,
        ...(chosen.value.length ? { containers: [...chosen.value] } : {}),
      },
    ])
    open.value = false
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
    <button type="button" class="btn" data-test="log-open" @click="start">
      {{ t('logs.search.open') }}
    </button>
    <!-- changed by DM-323: a window in the middle of the screen -->
    <ModalWindow
      v-if="open"
      :title="t('logs.search.title')"
      test-id="log-window"
      @close="open = false"
    >
      <form @submit.prevent>
        <div class="mb">
          <span class="lab">{{ t('logs.search.text') }}</span>
          <input
            v-model="text"
            class="field mono"
            type="search"
            autocomplete="off"
            spellcheck="false"
            :placeholder="t('logs.search.text_hint', { example: EXAMPLE })"
            data-test="log-text"
          />
          <template v-if="containers?.length">
            <span class="lab">{{ t('logs.search.containers') }}</span>
            <div class="containers" data-test="log-containers">
              <label v-for="name in containers" :key="name" class="opt">
                <input
                  v-model="chosen"
                  type="checkbox"
                  :value="name"
                  :data-test="`log-container-${name}`"
                />
                <code>{{ name }}</code>
              </label>
            </div>
            <span class="mu small">{{
              chosen.length ? t('logs.search.some', { count: chosen.length }) : t('logs.search.all')
            }}</span>
          </template>
          <span class="lab">{{ t('logs.search.since') }}</span>
          <input
            v-model="since"
            class="field mono"
            :placeholder="t('logs.search.since_hint')"
            data-test="log-since"
          />
          <span class="lab">{{ t('logs.search.lines') }}</span>
          <input
            v-model="lines"
            class="field mono"
            inputmode="numeric"
            :placeholder="t('logs.search.lines_hint')"
            data-test="log-lines"
          />
          <ApiErrorNote v-if="error" :error="error" />
        </div>
        <div class="mf">
          <LiveButton look="main" :act="search" :disabled="!ready" test-id="log-go" submit>
            {{ t('logs.search.go') }}
          </LiveButton>
          <button type="button" class="btn" @click="open = false">
            {{ t('common.cancel') }}
          </button>
        </div>
      </form>
    </ModalWindow>
  </section>
</template>

<style scoped>
.log-search {
  padding: 12px 14px;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.log-search h2 {
  margin: 0;
}
.containers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
}
.small {
  font-size: 12px;
}
</style>
