<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import LiveButton from './LiveButton.vue'
import type { RunPage } from '../run'
import type { RunRow } from '../server'
import { stepWord } from '../words'
import { codeText, paramsOf } from '../codes'

// The installation of a server, on its card (DM-246, the board "Установка"):
// while it runs -- the product, the step it is at, for how long, a link to all
// its steps; once it stopped red -- the step it stopped at and why, and
// "repeat the installation".

const props = defineProps<{
  serverId: string
  runs: RunRow[]
  product: string
  retry: () => Promise<boolean>
}>()
const { t, locale } = useI18n()
const api = useApi()
const POLL_MS = 3000

const installs = computed(() => props.runs.filter((run) => run.verb === 'install'))
const running = computed(() => installs.value.find((run) => run.running) ?? null)
// the newest installation, stopped red and not followed by a green one
const stopped = computed(() => {
  const last = installs.value[0]
  return last && !last.running && last.verdict?.result === 'red' ? last : null
})

const page = ref<RunPage | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined

async function poll(): Promise<void> {
  const run = running.value
  if (!run) return
  try {
    page.value = await api.get<RunPage>(
      apiPath`/api/v1/servers/${props.serverId}/runs/${run.run_id}`,
    )
  } catch {
    // the card shows what it has; the next poll tries again
  }
  timer = setTimeout(() => void poll(), POLL_MS)
}

watch(
  () => running.value?.run_id,
  (now) => {
    clearTimeout(timer)
    page.value = null
    if (now) void poll()
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(timer))

// DM-252 (the machine's DM-250): "step N of M" of the main phase, as the
// running step says it; a machine before it -- "step N"
const step = computed(() => {
  const current = page.value?.progress?.current
  return {
    n: current?.index ?? (page.value?.progress?.done ?? 0) + 1,
    m: current?.total ?? null,
  }
})
const stepLine = computed(() =>
  step.value.m === null
    ? t('install.step', { n: step.value.n, m: minutes.value })
    : t('install.step_of', { n: step.value.n, total: step.value.m, m: minutes.value }),
)
const share = computed(() =>
  step.value.m === null ? '33%' : String(Math.round((step.value.n / step.value.m) * 100)) + '%',
)

const minutes = computed(() => {
  const started = running.value?.started_at
  return started ? Math.max(0, Math.round((Date.now() - Date.parse(started)) / 60000)) : 0
})

// The step it stopped at and why, in the machine's words.
const failed = computed(() => {
  const steps = stopped.value?.findings?.steps ?? []
  return steps.find((step) => step.status === 'failed') ?? null
})
const why = computed(() => {
  const reason = failed.value?.reason ?? null
  const code = typeof reason?.['code'] === 'string' ? reason['code'] : null
  if (code === null || reason === null) return null
  return codeText(locale.value, code, paramsOf(reason)) ?? code
})
</script>

<template>
  <section v-if="running" class="install going" data-test="install-going">
    <div class="row">
      <b>{{ t('install.going', { product }) }}</b>
      <span class="mu" data-test="install-step">{{ stepLine }}</span>
    </div>
    <div class="bar"><span :style="{ width: share }"></span></div>
    <span v-if="page?.progress?.current" class="mu" data-test="install-now">{{
      t('install.now', { step: stepWord(page.progress.current.name, locale) })
    }}</span>
    <RouterLink
      :to="{ name: 'run', params: { serverId, runId: running.run_id } }"
      data-test="install-run"
      >{{ t('install.all_steps') }}</RouterLink
    >
  </section>
  <section v-else-if="stopped" class="install stopped" data-test="install-stopped">
    <b>{{
      failed
        ? t('install.stopped_at', { step: stepWord(failed.name, locale) })
        : t('install.stopped')
    }}</b>
    <code v-if="why" class="mono" data-test="install-why">{{ why }}</code>
    <div class="line">
      <LiveButton look="main" :act="retry" :busy="t('live.saving')" test-id="install-retry">{{
        t('install.retry')
      }}</LiveButton>
      <RouterLink
        :to="{ name: 'run', params: { serverId, runId: stopped.run_id } }"
        data-test="install-stopped-run"
        >{{ t('install.all_and_log') }}</RouterLink
      >
    </div>
  </section>
</template>

<style scoped>
.install {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--bd);
  margin-bottom: 16px;
}
.install.going {
  border-color: var(--ac);
}
.install.stopped {
  border-color: var(--err);
  background: var(--err-bg);
}
.row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.bar {
  height: 6px;
  border-radius: 3px;
  background: var(--bd);
  overflow: hidden;
}
.bar span {
  display: block;
  height: 100%;
  background: var(--ac);
}
.line {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
</style>
