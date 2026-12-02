<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConnectBox from '../components/ConnectBox.vue'
import LiveButton from '../components/LiveButton.vue'
import SecretsBox from '../components/SecretsBox.vue'
import { codeText } from '../codes'
import type { Connection } from '../connect'

// A new server (DM-157; changed by DM-241, board "Подключить сервер"): its
// passport first. The person drops the passport's file -- or chooses it --
// and the Panel checks it with the pinned machine's loader: the problems in
// words, nothing kept; a passport that passes says the server it makes, and
// "save" keeps it in primer-ops encrypted and gives the one command of the
// new server (ConnectBox), then waits for the box.

interface Problem {
  path: string
  code: string
}
interface Checked {
  problems: Problem[]
  name: string | null
  role: string | null
  domains: Record<string, string>
  packages: string[]
  // DM-244: the passport's secrets -- every key of asked, each typed here
  secrets: string[]
}

const props = defineProps<{ projectId: string }>()
const { t, te, locale } = useI18n()
const api = useApi()

const MAX_BYTES = 1024 * 1024

const text = ref<string | null>(null)
const secrets = ref<Record<string, string>>({})
const checked = ref<Checked | null>(null)
const made = ref<Connection | null>(null)
const error = ref<unknown>(null)
const tooBig = ref(false)
const over = ref(false)
const picker = ref<HTMLInputElement | null>(null)
let reading = 0

const base = () => apiPath`/api/v1/projects/${props.projectId}/servers`

// A problem in words: the Panel's own (another project's product, a name
// taken), or the pinned machine's rule -- `passport/<code>` of its catalog,
// which names the field itself (its parameter `path`).
function said(problem: Problem): string {
  const own = `connect.problem.${problem.code}`
  if (te(own)) return `${problem.path}: ${t(own)}`
  const rule = codeText(locale.value, 'passport/' + problem.code, { path: problem.path })
  return rule ?? `${problem.path}: ${t('connect.rule')}`
}

async function take(file: File | undefined): Promise<void> {
  if (!file) return
  const mine = ++reading
  error.value = null
  checked.value = null
  secrets.value = {}
  tooBig.value = file.size > MAX_BYTES
  if (tooBig.value) return
  const read = await file.text()
  if (mine !== reading) return
  text.value = read
  try {
    checked.value = await api.post<Checked>(apiPath`${base()}/check`, { passport: read })
  } catch (failure: unknown) {
    error.value = failure
  }
}

function dropped(event: DragEvent): void {
  over.value = false
  void take(event.dataTransfer?.files[0])
}

function picked(event: Event): void {
  const input = event.target as HTMLInputElement
  void take(input.files?.[0])
  input.value = ''
}

async function save(): Promise<boolean> {
  if (text.value === null) return false
  error.value = null
  try {
    made.value = await api.post<Connection>(base(), {
      passport: text.value,
      secrets: secrets.value,
    })
    secrets.value = {}
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

const good = computed(() => checked.value !== null && checked.value.problems.length === 0)

// "Save" only with every secret typed (DM-244).
const typed = computed(() =>
  (checked.value?.secrets ?? []).every((path) => Boolean(secrets.value[path])),
)

const facts = computed(() =>
  checked.value === null
    ? ''
    : [
        ...Object.values(checked.value.domains),
        ...checked.value.packages.map((name) => t('connect.brand', { name })),
      ].join(' · '),
)

const details = computed(() =>
  (checked.value?.problems ?? []).map((p) => p.path + ' [' + p.code + ']').join('\n'),
)

onBeforeUnmount(() => {
  reading += 1
})
</script>

<template>
  <main class="wrap mid connect">
    <div class="crumb">
      <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink>
      / {{ t('connect.title') }}
    </div>
    <h1>{{ t('connect.title') }}</h1>
    <p class="lead">{{ t('connect.lead') }}</p>

    <template v-if="made === null">
      <p class="step-label">{{ t('connect.step_passport') }}</p>
      <div
        class="drop"
        :class="{ over }"
        data-test="drop"
        @dragover.prevent="over = true"
        @dragleave="over = false"
        @drop.prevent="dropped"
      >
        <b>{{ t('connect.drop') }}</b>
        <span class="mu">{{ t('connect.or') }}</span>
        <button type="button" class="btn" data-test="choose" @click="picker?.click()">
          {{ t('connect.choose') }}
        </button>
        <input
          ref="picker"
          type="file"
          accept=".yaml,.yml,text/yaml,application/yaml"
          class="hidden"
          :aria-label="t('connect.choose')"
          data-test="file"
          @change="picked"
        />
        <span class="mu small">{{ t('connect.file_hint') }}</span>
      </div>
      <p v-if="tooBig" class="note err" data-test="too-big">{{ t('connect.too_big') }}</p>
      <ApiErrorNote v-if="error" :error="error" />

      <div v-if="checked && !good" class="res bad" data-test="problems">
        <div>
          <b>{{ t('connect.refused', { n: checked.problems.length }) }}</b>
          <ul>
            <li v-for="problem in checked.problems" :key="problem.path + problem.code">
              {{ said(problem) }}
            </li>
          </ul>
          <span class="mu">{{ t('connect.fix') }}</span>
          <details class="tech">
            <summary>{{ t('config_details') }}</summary>
            <pre>{{ details }}</pre>
          </details>
        </div>
      </div>

      <div v-if="checked && good" class="res ok made" data-test="good">
        <div>
          <b data-test="good-name">{{ checked.name }} · {{ t(`w.role.${checked.role}`) }}</b>
          <span class="mu" data-test="good-facts">{{ facts }}</span>
        </div>
      </div>
    </template>

    <SecretsBox
      v-if="made === null && checked && good && checked.secrets.length"
      v-model="secrets"
      :secrets="checked.secrets"
    />
    <div v-if="made === null && checked && good" class="btns save-row">
      <LiveButton look="main" :act="save" :disabled="!typed" test-id="save">
        {{ t('connect.save') }}
      </LiveButton>
    </div>

    <ConnectBox v-else-if="made !== null" :server-id="made.server.id" :connection="made" />
  </main>
</template>

<style scoped>
.step-label {
  color: var(--mu);
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin: 16px 0 8px;
}
.drop {
  border: 1px dashed var(--bd);
  border-radius: 8px;
  padding: 32px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  text-align: center;
}
.drop.over {
  border-color: var(--ac);
  background: var(--ac-bg);
}
.hidden {
  display: none;
}
.small {
  font-size: 12px;
}
.made {
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 16px;
}
.save-row {
  margin-top: 12px;
}
.res ul {
  margin: 8px 0;
  padding-left: 18px;
}
</style>
