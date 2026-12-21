<script setup lang="ts">
import { computed, inject, nextTick, onMounted, provide, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import LiveButton from './LiveButton.vue'
import ModalWindow from './ModalWindow.vue'
import RoleChange from './RoleChange.vue'
import SecretsBox from './SecretsBox.vue'
import { codeText } from '../codes'
import type { FleetServer } from '../fleet'
import { mayEdit, shown, type Edited, type Passport } from '../passport'
import { useMeStore } from '../stores/me'
import CardKeys from './CardKeys.vue'
import { PASSPORT_EDIT, ROLE_OPEN } from '../passportEdit'
import { BRAND, SERVER } from '../cards'

// A server's passport (DM-158): read from primer-ops, the secrets by name and
// state only. With the permission `passport` a field is changed, a secret
// typed in, and "apply" queues `update` ("are you sure?" on prod). Changed by
// DM-310 (the owner's word 08.12, 09.12; the dispatcher's Р4): the secrets
// with their values in the open, each with "Copy"; the parameters a section of
// their own; no "apply" here -- a save says "Apply on the server →", the
// server's card with its window. Read
// once, after an action that went, and by "read again": every reading is a
// fetch of primer-ops. A refusal stays on the screen (no reading after it).
// A secret's value is wiped from the page as its request leaves -- whatever
// the answer, the person types it again. Changed by DM-328 (the owner's word
// 20.12: one page of the server, a card a component): a key is edited there,
// in the card of its component (`src/passportEdit.ts`); here -- the passport
// whole: its copy in GitHub, a new file or text, the secrets the machine
// found missing, the role, what the machine refuses.
// Changed by DM-344 (the mock-up "Passport"): a tab of the server's page --
// every key of the passport here again, by part, a block each (its name as the
// passport and the snapshot say it), with its value and "Edit"; what the
// version declares is read here (Р4).
const props = defineProps<{
  serverId: string
  // the blocks: the product's stack, each part's, the stacks only the passport
  // names; "server" and the packages besides
  cards?: string[]
  product?: string | null
  versions?: Record<string, string>
}>()
// the keys' edits are the server's page's (alone, the tab shows no blocks)
const edit = inject(PASSPORT_EDIT, null)
const blocks = computed(() => {
  const found = edit?.passport.value ?? null
  if (!edit || !shown(found)) return []
  const packages = found.fields.some((field) => field.path[0] === 'packages')
  return [SERVER, ...(props.cards ?? []), ...(packages ? [BRAND] : [])]
})
const keysWindow = computed(
  () =>
    edit !== null &&
    (edit.editing.value !== null ||
      edit.secret.value !== null ||
      edit.param.value !== null ||
      edit.removing.value !== null),
)
onMounted(() => edit?.wantDeclared())
// DM-344: "Add the setting" leads here with the part (`?part=`): its block
// in sight, open
const route = useRoute()
const root = ref<HTMLElement | null>(null)
watch(
  [blocks, () => route.query['part']],
  async ([found, part]) => {
    if (typeof part !== 'string' || !found.includes(part)) return
    await nextTick()
    const element = root.value?.querySelector<HTMLDetailsElement>(`[data-test="block-${part}"]`)
    if (!element) return
    element.open = true
    element.scrollIntoView?.({ block: 'start' })
  },
  { immediate: true },
)

const { t, te, locale } = useI18n()
const api = useApi()
const me = useMeStore()
const head = ref<FleetServer | null>(null)
const passport = ref<Passport | null>(null)
const missingServer = ref(false)
const error = ref<unknown>(null)
const busy = ref(false)
const saved = ref<Edited | null>(null)

const base = () => apiPath`/api/v1/servers/${props.serverId}`
const editable = computed(() => head.value !== null && mayEdit(me.me, head.value.project.id))

// A request of the page: false -- it failed, and the error is shown.
async function act(run: () => Promise<unknown>): Promise<boolean> {
  busy.value = true
  error.value = null
  try {
    await run()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  } finally {
    busy.value = false
  }
}

// --- DM-252: the role --------------------------------------------------------
const roleOpen = ref(false)
// DM-344: the role's "Edit" in its row, the owner's alone (the dispatcher)
const mayRole = computed(
  () =>
    me.me?.is_superadmin === true &&
    shown(passport.value) &&
    head.value !== null &&
    head.value.role !== 'preview',
)
provide(ROLE_OPEN, { may: mayRole, open: () => (roleOpen.value = true) })

async function roleChanged(): Promise<void> {
  roleOpen.value = false
  await load() // the head and the passport, both of the new role
}

// --- DM-246: "refresh from GitHub <name>" ---------------------------------
interface Difference {
  base: number | null
  store_version: number | null
  fields: { path: string; panel: unknown; store: unknown }[]
  secrets: { path: string; change: 'changed' | 'added' | 'removed' }[]
  same: boolean
}
const storeOpen = ref(false)
const difference = ref<Difference | null>(null)
const storeName = computed(() => {
  const found = passport.value
  return found && 'store' in found ? found.store : (me.me?.store ?? '')
})

async function openStore(): Promise<void> {
  storeOpen.value = true
  difference.value = null
  error.value = null
  try {
    difference.value = await api.long<Difference>(
      'GET',
      apiPath`/api/v1/servers/${props.serverId}/passport/store`,
    )
  } catch (failure: unknown) {
    error.value = failure
    storeOpen.value = false
  }
}

function closeStore(): void {
  storeOpen.value = false
  difference.value = null
}

async function takeStore(): Promise<boolean> {
  if (!difference.value) return false
  error.value = null
  try {
    saved.value = await api.long<Edited>(
      'POST',
      apiPath`/api/v1/servers/${props.serverId}/passport/store`,
      { base: difference.value.base },
    )
    closeStore()
    await load()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

function shownValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  return typeof value === 'string' ? value : JSON.stringify(value)
}

// The time of a moment, as the screen says the next try.
function at(moment: string | null): string {
  if (!moment) return '—'
  return new Intl.DateTimeFormat(locale.value, { hour: '2-digit', minute: '2-digit' }).format(
    new Date(moment),
  )
}

// --- DM-244: the passport replaced by a new file -------------------------
interface Problem {
  path: string
  code: string
}
interface NewChecked {
  problems: Problem[]
  secrets: string[]
  known: string[]
  name: string | null
  role: string | null
  domains: Record<string, string>
  // DM-323: what the new file changes -- "was -> will be"
  fields?: { path: string; panel: unknown; store: unknown }[]
  secret_changes?: { path: string; change: 'changed' | 'added' | 'removed' }[]
}
const replacing = ref(false)
// G7: the frame lights up while a file is held over it
const over = ref(false)
function dropped(event: DragEvent): void {
  over.value = false
  void dropNew(event.dataTransfer?.files[0])
}
const picker = ref<HTMLInputElement | null>(null)
const newText = ref<string | null>(null)
const newChecked = ref<NewChecked | null>(null)
const newSecrets = ref<Record<string, string>>({})

const newReady = computed(
  () =>
    newChecked.value !== null &&
    newChecked.value.problems.length === 0 &&
    newChecked.value.secrets.every((path) => Boolean(newSecrets.value[path])),
)

// A problem in words: the Panel's own, or the machine's rule of its catalog.
function said(problem: Problem): string {
  const own = `connect.problem.${problem.code}`
  if (te(own)) return `${problem.path}: ${t(own)}`
  const rule = codeText(locale.value, 'passport/' + problem.code, { path: problem.path })
  return rule ?? `${problem.path}: ${t('connect.rule')}`
}

async function dropNew(file: File | undefined): Promise<void> {
  if (!file) return
  await checkNew(await file.text())
}

// DM-325 (the owner's word: a phone uploads no file): the passport's text
// pasted into the window -- the same check, the same "was -> will be"
const pasted = ref('')
async function pasteNew(): Promise<boolean> {
  if (pasted.value.trim() === '') return false
  await checkNew(pasted.value)
  pasted.value = ''
  return newChecked.value !== null
}

async function checkNew(text: string): Promise<void> {
  error.value = null
  newChecked.value = null
  newSecrets.value = {}
  newText.value = text
  try {
    newChecked.value = await api.post<NewChecked>(
      apiPath`/api/v1/servers/${props.serverId}/passport/file/check`,
      { passport: newText.value },
    )
  } catch (failure: unknown) {
    error.value = failure
  }
}

// The new passport said in one line once taken (changed by DM-244, the
// customer's comfort): the frame goes, "replace" and "remove" stay.
const newAdded = computed(() => {
  const found = newChecked.value
  if (found === null || found.name === null) return ''
  return [found.name, found.role ? t(`w.role.${found.role}`) : '', ...Object.values(found.domains)]
    .filter(Boolean)
    .join(' · ')
})

function removeNew(): void {
  newText.value = null
  newChecked.value = null
  newSecrets.value = {}
  error.value = null
}

function closeReplace(): void {
  replacing.value = false
  newText.value = null
  newChecked.value = null
  newSecrets.value = {}
}

async function replace(): Promise<boolean> {
  if (newText.value === null) return false
  error.value = null
  try {
    saved.value = await api.request<Edited>(
      'PUT',
      apiPath`/api/v1/servers/${props.serverId}/passport/file`,
      { passport: newText.value, secrets: newSecrets.value },
    )
    closeReplace()
    await load()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

// --- DM-244 (P3): the secrets the machine found missing, each set as a
// replaced secret (DM-158), one after another on the commit of the last
const missingValues = ref<Record<string, string>>({})
const missingOpen = ref(false)
const missingReady = computed(() => {
  const found = passport.value
  return (
    shown(found) &&
    (found.missing ?? []).length > 0 &&
    (found.missing ?? []).every((path) => Boolean(missingValues.value[path]))
  )
})

async function saveMissing(): Promise<boolean> {
  const found = passport.value
  if (!shown(found)) return false
  let base = found.base
  error.value = null
  try {
    for (const path of found.missing ?? []) {
      const [stack, key] = path.split('.')
      const made = await api.request<Edited>(
        'PUT',
        apiPath`/api/v1/servers/${props.serverId}/passport/secret`,
        { base, stack, key, value: missingValues.value[path] },
      )
      base = made.version
      saved.value = made
    }
    missingValues.value = {}
    missingOpen.value = false
    await load()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

async function load(): Promise<boolean> {
  return act(async () => {
    try {
      const [found, read] = await Promise.all([
        api.get<FleetServer>(base()),
        api.get<Passport>(apiPath`${base()}/passport`),
      ])
      head.value = found
      passport.value = read
    } catch (failure: unknown) {
      if (failure instanceof ApiError && failure.status === 404) {
        missingServer.value = true
        return
      }
      throw failure
    }
  })
}

onMounted(() => void load())
</script>

<template>
  <section ref="root" class="passport" data-test="passport-tab">
    <p v-if="missingServer" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="head">
        <!-- DM-252: the role, the owner's alone -->
        <button
          v-if="mayRole && blocks.length === 0"
          type="button"
          class="btn right"
          data-test="role-open"
          @click="roleOpen = true"
        >
          {{ t('role.open') }}
        </button>
        <button
          v-if="editable && storeName"
          type="button"
          class="btn"
          :class="{ right: !me.me?.is_superadmin }"
          data-test="store-open"
          @click="openStore"
        >
          {{ t('passport.from_store', { store: storeName }) }}
        </button>
        <button
          v-if="editable && !replacing"
          type="button"
          class="btn"
          data-test="replace-passport"
          @click="replacing = true"
        >
          {{ t('passport.replace_passport') }}
        </button>
        <LiveButton :class="{ right: !editable }" :act="load" :disabled="busy" test-id="reread">
          {{ t('passport.reread') }}
        </LiveButton>
      </div>
      <p class="lead" data-test="passport-lead">{{ t('passport.lead') }}</p>
      <ApiErrorNote v-if="error" :error="error" />
      <p v-if="saved" class="hint-note ok" data-test="saved">
        {{ t('passport.saved') }} {{ saved.version }} ·
        <RouterLink
          :to="{ name: 'server', params: { serverId }, query: { apply: '1' } }"
          data-test="saved-apply"
          >{{ t('apply.saved') }}</RouterLink
        >
      </p>

      <RoleChange
        v-if="roleOpen && head && shown(passport)"
        :server-id="serverId"
        :role="head.role"
        :base="passport.base"
        @close="roleOpen = false"
        @changed="roleChanged"
      />

      <!-- DM-246: "refresh from GitHub <name>": the difference, then the word -->
      <!-- changed by DM-323: a window in the middle of the screen -->
      <ModalWindow
        v-if="storeOpen"
        :title="t('passport.from_store', { store: storeName })"
        test-id="store-box"
        @close="closeStore"
      >
        <div class="mb store">
          <p v-if="!difference" class="mu">
            <span class="spin small"></span> {{ t('passport.store_reading') }}
          </p>
          <template v-else>
            <p v-if="difference.same" data-test="store-same">
              {{ t('passport.store_same', { store: storeName }) }}
            </p>
            <template v-else>
              <p data-test="store-versions">
                {{
                  t('passport.store_versions', {
                    store: storeName,
                    theirs: difference.store_version ?? '—',
                    ours: difference.base ?? '—',
                  })
                }}
              </p>
              <div class="scroll">
                <table class="diff" data-test="store-diff">
                  <thead>
                    <tr>
                      <th>{{ t('passport.store_field') }}</th>
                      <th>{{ t('passport.store_ours') }}</th>
                      <th>{{ t('passport.store_theirs', { store: storeName }) }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="change in difference.fields" :key="change.path">
                      <td>
                        <code>{{ change.path }}</code>
                      </td>
                      <td>{{ shownValue(change.panel) }}</td>
                      <td>{{ shownValue(change.store) }}</td>
                    </tr>
                    <tr v-for="change in difference.secrets" :key="change.path">
                      <td>
                        <code>{{ change.path }}</code>
                      </td>
                      <td colspan="2">{{ t(`passport.store_secret.${change.change}`) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </template>
        </div>
        <div class="mf">
          <LiveButton
            v-if="difference && !difference.same"
            look="main"
            :act="takeStore"
            :busy="t('live.saving')"
            test-id="store-take"
            >{{ t('passport.store_take') }}</LiveButton
          >
          <button type="button" class="btn" data-test="store-close" @click="closeStore">
            {{ difference?.same ? t('common.close') : t('common.cancel') }}
          </button>
        </div>
      </ModalWindow>

      <!-- DM-244: the server's passport replaced by a new file -->
      <!-- changed by DM-323: a window in the middle of the screen -->
      <ModalWindow
        v-if="replacing"
        :title="t('passport.replace_passport')"
        test-id="replace-box"
        @close="closeReplace"
      >
        <div class="mb replace">
          <input
            ref="picker"
            class="hidden"
            type="file"
            accept=".yaml,.yml,text/yaml,application/yaml"
            :aria-label="t('connect.choose')"
            data-test="replace-file"
            @change="dropNew(($event.target as HTMLInputElement).files?.[0])"
          />
          <div v-if="newText !== null" class="added" data-test="replace-added">
            <span
              ><b>{{ t('connect.added') }}</b>
              <span data-test="replace-added-what">{{ newAdded }}</span></span
            >
            <span class="btns">
              <button type="button" class="btn" data-test="replace-again" @click="picker?.click()">
                {{ t('connect.replace_file') }}
              </button>
              <button type="button" class="btn" data-test="replace-remove" @click="removeNew">
                {{ t('connect.remove_file') }}
              </button>
            </span>
          </div>
          <div
            v-else
            class="drop"
            :class="{ over: over }"
            data-test="replace-drop"
            @dragover.prevent="over = true"
            @dragleave="over = false"
            @drop.prevent="dropped($event)"
          >
            <b>{{ t('passport.replace_drop') }}</b>
            <span class="mu">{{ t('connect.or') }}</span>
            <button type="button" class="btn" data-test="replace-choose" @click="picker?.click()">
              {{ t('connect.choose') }}
            </button>
          </div>
          <template v-if="newText === null">
            <span class="lab">{{ t('passport.replace_paste') }}</span>
            <textarea
              v-model="pasted"
              class="field mono paste"
              autocomplete="off"
              spellcheck="false"
              data-test="replace-paste"
            ></textarea>
            <LiveButton :act="pasteNew" :disabled="pasted.trim() === ''" test-id="replace-take">{{
              t('passport.replace_take')
            }}</LiveButton>
          </template>
          <ul
            v-if="newChecked && newChecked.problems.length"
            class="err"
            data-test="replace-problems"
          >
            <li v-for="problem in newChecked.problems" :key="problem.path + problem.code">
              {{ said(problem) }}
            </li>
          </ul>
          <!-- DM-323: what the new file changes, before "Save" -->
          <div
            v-if="
              newChecked &&
              !newChecked.problems.length &&
              (newChecked.fields?.length || newChecked.secret_changes?.length)
            "
            class="scroll"
          >
            <table class="diff" data-test="replace-diff">
              <thead>
                <tr>
                  <th>{{ t('passport.store_field') }}</th>
                  <th>{{ t('passport.was') }}</th>
                  <th>{{ t('passport.will') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="change in newChecked.fields ?? []" :key="change.path">
                  <td>
                    <code>{{ change.path }}</code>
                  </td>
                  <td>{{ shownValue(change.panel) }}</td>
                  <td>{{ shownValue(change.store) }}</td>
                </tr>
                <tr v-for="change in newChecked.secret_changes ?? []" :key="change.path">
                  <td>
                    <code>{{ change.path }}</code>
                  </td>
                  <td colspan="2">{{ t(`passport.store_secret.${change.change}`) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p
            v-else-if="newChecked && !newChecked.problems.length"
            class="mu"
            data-test="replace-same"
          >
            {{ t('passport.replace_same') }}
          </p>
          <SecretsBox
            v-if="newChecked && !newChecked.problems.length"
            v-model="newSecrets"
            :secrets="newChecked.secrets"
            :known="newChecked.known"
            :project="head?.project.id"
            :role="head?.role"
          />
        </div>
        <div class="mf">
          <LiveButton look="main" :act="replace" :disabled="!newReady" test-id="replace-save">{{
            t('passport.replace_save')
          }}</LiveButton>
          <button type="button" class="btn" data-test="replace-cancel" @click="closeReplace">
            {{ t('passport.replace_cancel') }}
          </button>
        </div>
      </ModalWindow>

      <!-- DM-244 (P3): what the machine found missing; changed by DM-323: typed
           in a window, the page says it and opens it -->
      <p
        v-if="shown(passport) && passport.missing?.length && editable"
        class="hint-note err copy-line"
        data-test="missing-note"
      >
        <b>{{ t('passport.missing_title') }}</b>
        <button type="button" class="btn" data-test="missing-open" @click="missingOpen = true">
          {{ t('passport.missing_open') }}
        </button>
      </p>
      <ModalWindow
        v-if="missingOpen && shown(passport) && passport.missing?.length"
        :title="t('passport.missing_title')"
        test-id="missing"
        @close="missingOpen = false"
      >
        <div class="mb">
          <p class="mu">{{ t('passport.missing_hint') }}</p>
          <SecretsBox
            v-model="missingValues"
            :secrets="passport.missing"
            :project="head?.project.id"
            :role="head?.role"
          />
        </div>
        <div class="mf">
          <LiveButton
            look="main"
            :act="saveMissing"
            :disabled="!missingReady"
            :busy="t('live.saving')"
            test-id="missing-save"
            >{{ t('passport.missing_save') }}</LiveButton
          >
          <button type="button" class="btn" @click="missingOpen = false">
            {{ t('common.cancel') }}
          </button>
        </div>
      </ModalWindow>

      <template v-if="passport">
        <p v-if="passport.state === 'absent'" class="hint-note" data-test="state-absent">
          {{ t('passport.absent', { store: passport.store }) }}
        </p>
        <!-- DM-246: the move from GitHub failed -- why, and the way back -->
        <p
          v-else-if="passport.state === 'not-moved'"
          class="hint-note err copy-line"
          data-test="state-not-moved"
        >
          <span class="cdot bad"></span>
          {{ t('passport.not_moved', { store: passport.store, said: passport.said }) }}
          <button
            v-if="editable"
            type="button"
            class="link-btn"
            data-test="store-from-not-moved"
            @click="openStore"
          >
            {{ t('passport.from_store', { store: passport.store }) }}
          </button>
        </p>
        <p v-else-if="passport.state === 'unread'" class="hint-note err" data-test="state-unread">
          {{ t('passport.unread', { version: passport.version }) }}
        </p>

        <template v-else>
          <!-- DM-246: the copy in GitHub -- one of three lines of the board -->
          <p class="copy-line" data-test="copy">
            <span
              class="cdot"
              :class="passport.copy.behind ? (passport.copy.error ? 'warn' : 'idle') : 'ok'"
            ></span>
            {{ t('passport.version_n', { n: passport.version }) }} ·
            <template v-if="!passport.copy.behind">{{
              t('passport.copy_same', { store: passport.store, n: passport.copy.version })
            }}</template>
            <template v-else-if="passport.copy.error">{{
              t('passport.copy_behind', {
                store: passport.store,
                n: passport.copy.version ?? '—',
                said: passport.copy.error,
                at: at(passport.copy.next_at),
              })
            }}</template>
            <template v-else>{{ t('passport.copy_coming', { store: passport.store }) }}</template>
          </p>
          <div
            v-if="passport.problems.length"
            class="hint-note err"
            role="alert"
            data-test="problems"
          >
            <div>
              <b>{{ t('passport.problems') }}</b>
              <ul>
                <li v-for="problem in passport.problems" :key="problem">{{ problem }}</li>
              </ul>
            </div>
          </div>

          <!-- DM-344: every key, by part -- a block each (the mock-up) -->
          <ApiErrorNote v-if="edit?.error.value && !keysWindow" :error="edit.error.value" />
          <details
            v-for="card in blocks"
            :key="card"
            class="box block"
            open
            :data-test="`block-${card}`"
          >
            <summary>
              <b>{{ card === BRAND ? 'packages' : card }}</b>
              <span class="mu">{{
                card === SERVER
                  ? t('passport.block_server')
                  : card === product
                    ? t('passport.block_product')
                    : (versions?.[card] ?? '')
              }}</span>
            </summary>
            <CardKeys :card="card" :product="product ?? null" />
          </details>
        </template>
      </template>
    </template>
  </section>
</template>

<style scoped>
.passport textarea {
  font: 12px var(--mono);
  min-height: 80px;
  background: var(--bar);
  color: var(--hi);
  border: 1px solid var(--bd);
  border-radius: 6px;
  padding: 8px;
}
.val {
  color: var(--hi);
}
details.box {
  padding: 0;
}
.stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
details.box summary {
  padding: 12px 16px;
}
.replace .drop {
  border: 1px dashed var(--bd);
  border-radius: 8px;
  padding: 20px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}
.hidden {
  display: none;
}
.replace .drop.over {
  border-color: var(--ac);
  background: var(--ac-bg);
}
.store {
  min-width: 0;
}
.paste {
  min-height: 140px;
}
.store .scroll {
  overflow-x: auto;
  max-width: 100%;
}
.store table,
.replace table {
  width: 100%;
  border-collapse: collapse;
}
.store td,
.store th,
.replace td,
.replace th {
  padding: 6px 8px;
  text-align: left;
  border-bottom: 1px solid var(--bd);
  word-break: break-word;
}
.copy-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cdot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: 0 0 8px;
  background: var(--mu);
}
.cdot.ok {
  background: var(--ok);
}
.cdot.warn {
  background: var(--warn);
}
.cdot.bad {
  background: var(--err);
}
code.k {
  word-break: break-all;
  min-width: 0;
}
/* DM-310: a long name wraps, never over its value */
.f .k,
.f .sec,
.val {
  min-width: 0;
  overflow-wrap: anywhere;
}
pre.tls {
  margin: 0;
  max-height: 140px;
  overflow: auto;
  white-space: pre-wrap;
  flex: 1 1 100%;
}
.grp {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
