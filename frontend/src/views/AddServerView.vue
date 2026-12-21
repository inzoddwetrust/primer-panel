<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConnectBox from '../components/ConnectBox.vue'
import RunningConnect from '../components/RunningConnect.vue'
import LiveButton from '../components/LiveButton.vue'
import SecretsBox from '../components/SecretsBox.vue'
import { codeText } from '../codes'
import type { Connection } from '../connect'
import { useMeStore } from '../stores/me'

// A new server (DM-157; changed by DM-241, board "Подключить сервер"): its
// passport first. The person drops the passport's file -- or chooses it --
// and the Panel checks it with the pinned machine's loader: the problems in
// words, nothing kept; a passport that passes says the server it makes, and
// "save" keeps it in primer-ops encrypted and gives the one command of the
// new server (ConnectBox), then waits for the box. Changed by DM-317: or a
// server that runs already -- no file: a token of the project and one command
// whose box sends the passport it runs on (RunningConnect).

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

// changed by DM-244, the customer's comfort: with no project in the address
// ("Подключить сервер" of the fleet) the project is chosen on this screen
const props = defineProps<{ projectId?: string }>()
const { t, te, locale } = useI18n()
const api = useApi()

const MAX_BYTES = 1024 * 1024

// DM-317: by its passport's file, or a server that runs already
const mode = ref<'passport' | 'running'>('passport')
const text = ref<string | null>(null)
const secrets = ref<Record<string, string>>({})
const checked = ref<Checked | null>(null)
const made = ref<Connection | null>(null)
const error = ref<unknown>(null)
const tooBig = ref(false)
const over = ref(false)
const picker = ref<HTMLInputElement | null>(null)
let reading = 0

// The projects a server may be added to: the person's with the permission
// `servers`; the superadmin's -- every project.
interface ProjectRow {
  id: string
  name: string
}
const projects = ref<ProjectRow[]>([])
const chosen = ref<string>(props.projectId ?? '')
const me = useMeStore()

async function loadProjects(): Promise<void> {
  if (props.projectId) return
  try {
    const all = await api.get<ProjectRow[]>('/api/v1/projects')
    const admin = me.me?.is_superadmin ?? false
    const mine = new Set(
      (me.me?.projects ?? [])
        .filter((p) => p.permissions.includes('servers'))
        .map((p) => p.project.id),
    )
    projects.value = all.filter((p) => admin || mine.has(p.id))
    if (projects.value.length === 1 && projects.value[0]) chosen.value = projects.value[0].id
  } catch (failure: unknown) {
    error.value = failure
  }
}

const base = () => apiPath`/api/v1/projects/${chosen.value}/servers`

// The dropped passport, said in one line once taken (changed by DM-244, the
// customer's comfort): the frame to drop it goes, "replace" and "remove" stay.
const fileName = ref('')
const added = computed(() => {
  const found = checked.value
  if (found === null || found.name === null) return fileName.value
  return [found.name, found.role ? t(`w.role.${found.role}`) : '', facts.value]
    .filter(Boolean)
    .join(' · ')
})

function removePassport(): void {
  reading += 1
  text.value = null
  checked.value = null
  secrets.value = {}
  fileName.value = ''
  error.value = null
  tooBig.value = false
}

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
  fileName.value = file.name
  await check()
}

// The passport taken, checked for the project chosen; a project chosen
// after the file -- the same file checked again for it.
async function check(): Promise<void> {
  if (text.value === null || chosen.value === '') return
  const mine = ++reading
  error.value = null
  try {
    const found = await api.post<Checked>(apiPath`${base()}/check`, { passport: text.value })
    if (mine === reading) checked.value = found
  } catch (failure: unknown) {
    error.value = failure
  }
}

watch(chosen, () => void check())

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
      // DM-228: install with the restore of a backup of the project
      ...(withRestore.value && restoreId.value ? { restore: restoreId.value } : {}),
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
const typed = computed(
  () =>
    (checked.value?.secrets ?? []).every((path) => Boolean(secrets.value[path])) &&
    (!withRestore.value || restoreId.value !== ''),
)

// DM-228: the project's backups, for an install with a restore
interface BackupRow {
  id: string
  made_at: string
  server: string | null
}
const projectBackups = ref<BackupRow[]>([])
const withRestore = ref(false)
const restoreId = ref('')

async function loadBackups(): Promise<void> {
  projectBackups.value = []
  if (!chosen.value) return
  try {
    const found = await api.get<{ others: BackupRow[] }>(
      apiPath`/api/v1/projects/${chosen.value}/backups`,
    )
    projectBackups.value = found.others
  } catch {
    // no list -- no install with a restore; the connection goes on
  }
}
// asked once the passport is good -- nothing asked of a project before
watch(
  () => (good.value ? chosen.value : ''),
  (project) => {
    if (project) void loadBackups()
  },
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

onMounted(() => void loadProjects())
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
      <div v-if="!projectId" class="f" data-test="project-choice">
        <label for="project">{{ t('connect.project') }}</label>
        <select id="project" v-model="chosen" data-test="project">
          <option value="" disabled>{{ t('connect.project_pick') }}</option>
          <option v-for="project in projects" :key="project.id" :value="project.id">
            {{ project.name }}
          </option>
        </select>
      </div>
      <div class="btns modes" data-test="modes">
        <button
          type="button"
          class="btn"
          :class="{ on: mode === 'passport' }"
          :aria-pressed="mode === 'passport'"
          data-test="mode-passport"
          @click="mode = 'passport'"
        >
          {{ t('connect.mode_passport') }}
        </button>
        <button
          type="button"
          class="btn"
          :class="{ on: mode === 'running' }"
          :aria-pressed="mode === 'running'"
          data-test="mode-running"
          @click="mode = 'running'"
        >
          {{ t('connect.mode_running') }}
        </button>
      </div>
      <p v-if="!projectId && chosen === '' && text !== null" class="note" data-test="pick-first">
        {{ t('connect.project_first') }}
      </p>
      <RunningConnect
        v-if="mode === 'running' && chosen !== ''"
        :key="chosen"
        :project-id="chosen"
      />
    </template>
    <template v-if="made === null && mode === 'passport'">
      <p class="step-label">{{ t('connect.step_passport') }}</p>
      <input
        ref="picker"
        type="file"
        accept=".yaml,.yml,text/yaml,application/yaml"
        class="hidden"
        :aria-label="t('connect.choose')"
        data-test="file"
        @change="picked"
      />
      <div v-if="text !== null" class="res ok added" data-test="added">
        <span
          ><b>{{ t('connect.added') }}</b> <span data-test="added-what">{{ added }}</span></span
        >
        <span class="btns">
          <button type="button" class="btn" data-test="replace-file" @click="picker?.click()">
            {{ t('connect.replace_file') }}
          </button>
          <button type="button" class="btn" data-test="remove-file" @click="removePassport">
            {{ t('connect.remove_file') }}
          </button>
        </span>
      </div>
      <div
        v-else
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
    </template>

    <SecretsBox
      v-if="made === null && mode === 'passport' && checked && good && checked.secrets.length"
      v-model="secrets"
      :secrets="checked.secrets"
      :project="chosen"
      :role="checked.role"
    />
    <!-- DM-228: install with the restore of a backup of the project -->
    <section
      v-if="made === null && mode === 'passport' && checked && good && projectBackups.length"
      class="box restore-with"
      data-test="restore-with"
    >
      <label class="choice">
        <input v-model="withRestore" type="checkbox" data-test="restore-with-check" />
        <span>{{ t('backups.connect.with') }}</span>
      </label>
      <select
        v-if="withRestore"
        v-model="restoreId"
        :aria-label="t('backups.connect.pick')"
        data-test="restore-with-pick"
      >
        <option value="" disabled>{{ t('backups.connect.pick') }}</option>
        <option v-for="row in projectBackups" :key="row.id" :value="row.id">
          {{ row.server }} · {{ new Date(row.made_at).toLocaleString(locale) }}
        </option>
      </select>
    </section>
    <div v-if="made === null && mode === 'passport' && checked && good" class="btns save-row">
      <LiveButton
        look="main"
        :act="save"
        :disabled="!typed"
        :busy="t('live.saving')"
        test-id="save"
      >
        {{ t('connect.save') }}
      </LiveButton>
    </div>

    <ConnectBox v-else-if="made !== null" :server-id="made.server.id" :connection="made" />
  </main>
</template>

<style scoped>
.step-label {
  color: var(--mu);
  font-size: 14px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin: 16px 0 8px;
}
.drop {
  border: 1px dashed var(--bd2);
  background: var(--sf);
  border-radius: 20px;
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
  font-size: 14px;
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
.modes {
  margin: 12px 0 4px;
}
.modes .btn.on {
  border-color: var(--ac);
  background: var(--ac-bg);
}
.res ul {
  margin: 8px 0;
  padding-left: 18px;
}
.restore-with {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  margin-top: 12px;
}
.choice {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
</style>
