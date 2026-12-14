<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import CopyButton from '../components/CopyButton.vue'
import LiveButton from '../components/LiveButton.vue'
import RoleChange from '../components/RoleChange.vue'
import SecretsBox from '../components/SecretsBox.vue'
import { draftOf, dropDraft, keepDraft } from '../drafts'
import { codeText } from '../codes'
import type { FleetServer } from '../fleet'
import {
  dotted,
  kindOf,
  mayEdit,
  ruleOf,
  shown,
  textOf,
  valueOf,
  type Edited,
  type Field,
  type Kind,
  type Passport,
} from '../passport'
import { useMeStore } from '../stores/me'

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
// the answer, the person types it again.
const props = defineProps<{ serverId: string }>()

const { t, te, locale } = useI18n()
const api = useApi()
const me = useMeStore()
const head = ref<FleetServer | null>(null)
const passport = ref<Passport | null>(null)
const missingServer = ref(false)
const error = ref<unknown>(null)
const busy = ref(false)
const saved = ref<Edited | null>(null)

interface FieldEdit {
  path: string[]
  kind: Kind
  text: string
  checked: boolean
}
const editing = ref<FieldEdit | null>(null)

interface SecretEdit {
  stack: string
  key: string
  tls: 'cert' | 'key' | null
  known: boolean
  value: string
}
const secret = ref<SecretEdit | null>(null)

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
  error.value = null
  newChecked.value = null
  newSecrets.value = {}
  newText.value = await file.text()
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

async function actThenLoad(run: () => Promise<unknown>): Promise<boolean> {
  if (!(await act(run))) return false
  return load()
}

// --- DM-268: a new parameter ----------------------------------------------
// The stacks the passport names already -- of its params and its secrets --
// and another typed; the forms of a stack and a key are the machine's, checked
// by the Panel's server (its refusal said under the form, the input kept).
interface NewParam {
  stack: string
  other: string
  key: string
  value: string
}
const param = ref<NewParam | null>(null)
const paramError = ref<unknown>(null)

const stacks = computed(() => {
  const found = passport.value
  if (!shown(found)) return []
  const named = found.fields
    .filter((field) => field.path[0] === 'params' && field.path.length === 3)
    .map((field) => field.path[1] ?? '')
  return [...new Set([...named, ...found.secrets.map((item) => item.stack)])].filter(Boolean).sort()
})

function startParam(): void {
  saved.value = null
  paramError.value = null
  param.value = { stack: stacks.value[0] ?? '', other: '', key: '', value: '' }
}

const paramPath = computed(() => {
  const form = param.value
  if (!form) return []
  return ['params', form.stack === '' ? form.other.trim() : form.stack, form.key.trim()]
})

// a key the screen sees at the stack already is no new one -- "Изменить"
const paramTaken = computed(() => {
  const found = passport.value
  const [, stack, key] = paramPath.value
  if (!shown(found) || !stack || !key) return false
  return found.fields.some((field) => field.path.join('.') === `params.${stack}.${key}`)
})

const paramReady = computed(() => {
  const form = param.value
  const [, stack, key] = paramPath.value
  return Boolean(form && stack && key && form.value !== '' && !paramTaken.value)
})

// The machine's findings of a refusal, in its words (as a role's change).
const paramRules = computed(() => {
  const failure = paramError.value
  if (!(failure instanceof ApiError) || failure.errorClass !== 'invalid') return []
  return [...failure.message.matchAll(/([\w.-]+) \[([\w.-]+)\]/g)].map(
    ([, path, code]) => codeText(locale.value, 'passport/' + code, { path }) ?? `${path} [${code}]`,
  )
})

async function saveParam(): Promise<boolean> {
  const found = passport.value
  const form = param.value
  if (!shown(found) || !form || !paramReady.value) return false
  paramError.value = null
  try {
    saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, {
      base: found.base,
      path: paramPath.value,
      value: form.value,
      new: true,
    })
  } catch (failure: unknown) {
    // said under the form; what was typed stays
    paramError.value = failure
    return false
  }
  param.value = null
  return load()
}

function startField(field: Field): void {
  saved.value = null
  editing.value = {
    path: field.path,
    kind: kindOf(field.value),
    text: textOf(field.value),
    checked: field.value === true,
  }
}

function saveField(): Promise<boolean | null> {
  const edit = editing.value
  if (!edit || !shown(passport.value)) return Promise.resolve(null)
  let value: unknown
  try {
    // v-model of an input of type number gives a number: the text, always
    value = valueOf(edit.kind, String(edit.text), edit.checked)
  } catch {
    error.value = new ApiError(0, 'invalid', t('passport.bad_json'), null)
    return Promise.resolve(false)
  }
  const body = { base: passport.value.base, path: edit.path, value }
  return actThenLoad(async () => {
    saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, body)
    editing.value = null
  })
}

// The draft's key of a secret on this page (DM-246, B3).
function draftKey(stack: string, key: string, tls: 'cert' | 'key' | null): string {
  return `${props.serverId}:${tls === null ? `${stack}.${key}` : `tls.${tls}`}`
}

function startSecret(stack: string, key: string, tls: 'cert' | 'key' | null): void {
  saved.value = null
  const value = draftOf(draftKey(stack, key, tls))
  secret.value = { stack, key, tls, known: stack !== '' || tls !== null, value }
}

function pathOf(item: { stack: string; key: string }): string {
  return [item.stack, item.key].join('.')
}

// A secret the passport names with no value yet (DM-246, ``empty``): its
// field on its own row, kept in the tab until saved.
const inline = ref<Record<string, string>>({})

function inlineValue(stack: string, key: string): string {
  const path = `${stack}.${key}`
  return inline.value[path] ?? draftOf(draftKey(stack, key, null))
}

function inlineTyped(stack: string, key: string, value: string): void {
  inline.value = { ...inline.value, [`${stack}.${key}`]: value }
  keepDraft(draftKey(stack, key, null), value)
}

function saveInline(stack: string, key: string): Promise<boolean | null> {
  const found = passport.value
  const value = inlineValue(stack, key)
  if (!shown(found) || value === '') return Promise.resolve(null)
  const body = { base: found.base, stack, key, value }
  return actThenLoad(async () => {
    saved.value = await api.put<Edited>(apiPath`${base()}/passport/secret`, body)
    dropDraft(draftKey(stack, key, null))
    inline.value = Object.fromEntries(
      Object.entries(inline.value).filter(([path]) => path !== `${stack}.${key}`),
    )
  })
}

function typed(value: string): void {
  const edit = secret.value
  if (!edit) return
  edit.value = value
  keepDraft(draftKey(edit.stack, edit.key, edit.tls), value)
}

function saveSecret(): Promise<boolean | null> {
  const edit = secret.value
  if (!edit || !shown(passport.value) || edit.value === '') return Promise.resolve(null)
  const body: Record<string, unknown> = { base: passport.value.base, value: edit.value }
  if (edit.tls !== null) body['tls'] = edit.tls
  else Object.assign(body, { stack: edit.stack, key: edit.key })
  // changed by DM-246 (B3): the typed value stays on an error -- kept in the
  // tab until it is saved, then wiped
  return actThenLoad(async () => {
    saved.value = await api.put<Edited>(apiPath`${base()}/passport/secret`, body)
    dropDraft(draftKey(edit.stack, edit.key, edit.tls))
    secret.value = null
  })
}

onMounted(() => void load())

// The canvas' board "Паспорт" (DM-221 B, the gate's В7): the fields in its
// sections -- the server, the addresses, the possibilities -- and the rest
// under "Other settings"; a field is saved alone (one commit), "Apply" is its
// own button; the role is shown, never edited (DM-158 A, the owner's); a
// secret has no date (sops keeps none per value). A field's word is the
// dictionary's (`passport.f.<path>`), another -- its path.
const SECTIONS: { key: string; paths: string[] }[] = [
  { key: 'server', paths: ['server.name', 'server.role', 'product.ref'] },
  { key: 'addresses', paths: ['domains.frontend', 'domains.api'] },
  { key: 'possibilities', paths: ['options', 'policies.backup.enabled'] },
]
const placed = new Set(SECTIONS.flatMap((s) => s.paths))

function section(paths: string[]): Field[] {
  const all = shown(passport.value) ? passport.value.fields : []
  return paths
    .map((path) => all.find((field) => dotted(field.path) === path))
    .filter((field): field is Field => field !== undefined)
}

// changed by DM-310: the parameters (`params.*`) a section of their own, in
// sight, not under "Other settings"
const params = computed(() =>
  (shown(passport.value) ? passport.value.fields : []).filter(
    (field) => field.path[0] === 'params',
  ),
)
const others = computed(() =>
  (shown(passport.value) ? passport.value.fields : []).filter(
    (field) =>
      !placed.has(dotted(field.path)) &&
      !dotted(field.path).startsWith('domains.') &&
      field.path[0] !== 'params',
  ),
)
const domains = computed(() =>
  (shown(passport.value) ? passport.value.fields : []).filter((field) =>
    dotted(field.path).startsWith('domains.'),
  ),
)

// A path as a key of the texts: vue-i18n reads a dot as a level, so the
// dots of a path become underscores (`server.name` -> `server_name`).
const keyOf = (field: Field) => field.path.join('_')

function word(field: Field): string {
  const key = `passport.f.${keyOf(field)}`
  return te(key) ? t(key) : dotted(field.path)
}

function hint(field: Field): string {
  const key = `passport.h.${keyOf(field)}`
  return te(key) ? t(key) : ''
}

function valueText(field: Field): string {
  if (dotted(field.path) === 'server.role' && typeof field.value === 'string') {
    return te(`w.role.${field.value}`) ? t(`w.role.${field.value}`) : field.value
  }
  if (typeof field.value === 'boolean') return field.value ? t('passport.on') : t('passport.off')
  // changed by DM-246 (V1): an option as the product names it
  if (dotted(field.path) === 'options' && Array.isArray(field.value)) {
    return field.value.map((o) => String(o)).join(' · ')
  }
  return textOf(field.value)
}

// The role is the owner's (DM-158 A): shown, never a button.
function changeable(field: Field): boolean {
  return editable.value && !['server.role', 'server.name'].includes(dotted(field.path))
}
</script>

<template>
  <main class="wrap mid passport">
    <p v-if="missingServer" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'fleet' }">{{ t('menu.fleet') }}</RouterLink> /
        <RouterLink :to="{ name: 'server', params: { serverId } }" data-test="to-server">{{
          head?.name ?? t('passport.to_server')
        }}</RouterLink>
        / {{ t('passport.title') }}
      </div>
      <div class="head">
        <h1>{{ t('passport.heading', { name: head?.name ?? '' }) }}</h1>
        <!-- DM-252: the role, the owner's alone -->
        <button
          v-if="me.me?.is_superadmin && shown(passport) && head && head.role !== 'preview'"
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
      <p class="lead">{{ t('passport.lead') }}</p>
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
      <section v-if="storeOpen" class="box store" role="dialog" data-test="store-box">
        <b>{{ t('passport.from_store', { store: storeName }) }}</b>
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
        <div class="btns">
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
      </section>

      <!-- DM-244: the server's passport replaced by a new file -->
      <section v-if="replacing" class="box replace" data-test="replace-box">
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
        <ul
          v-if="newChecked && newChecked.problems.length"
          class="err"
          data-test="replace-problems"
        >
          <li v-for="problem in newChecked.problems" :key="problem.path + problem.code">
            {{ said(problem) }}
          </li>
        </ul>
        <SecretsBox
          v-if="newChecked && !newChecked.problems.length"
          v-model="newSecrets"
          :secrets="newChecked.secrets"
          :known="newChecked.known"
          :project="head?.project.id"
          :role="head?.role"
        />
        <div class="btns">
          <LiveButton look="main" :act="replace" :disabled="!newReady" test-id="replace-save">{{
            t('passport.replace_save')
          }}</LiveButton>
          <button type="button" class="btn" data-test="replace-cancel" @click="closeReplace">
            {{ t('passport.replace_cancel') }}
          </button>
        </div>
      </section>

      <!-- DM-244 (P3): what the machine found missing, typed here -->
      <section
        v-if="shown(passport) && passport.missing?.length && editable"
        class="box missing"
        data-test="missing"
      >
        <b>{{ t('passport.missing_title') }}</b>
        <p class="mu">{{ t('passport.missing_hint') }}</p>
        <SecretsBox
          v-model="missingValues"
          :secrets="passport.missing"
          :project="head?.project.id"
          :role="head?.role"
        />
        <LiveButton
          look="main"
          :act="saveMissing"
          :disabled="!missingReady"
          :busy="t('live.saving')"
          test-id="missing-save"
          >{{ t('passport.missing_save') }}</LiveButton
        >
      </section>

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

          <div class="stack" data-test="fields">
            <section
              v-for="part in SECTIONS"
              v-show="
                section(part.key === 'addresses' ? domains.map((f) => dotted(f.path)) : part.paths)
                  .length
              "
              :key="part.key"
              class="box"
            >
              <h2>{{ t(`passport.section.${part.key}`) }}</h2>
              <div
                v-for="field in section(
                  part.key === 'addresses' ? domains.map((f) => dotted(f.path)) : part.paths,
                )"
                :key="dotted(field.path)"
                class="f"
                :data-test="`field-${dotted(field.path)}`"
              >
                <span class="k">{{ word(field) }}</span>
                <span class="sec">
                  <span class="val">{{ valueText(field) }}</span>
                  <button
                    v-if="changeable(field)"
                    type="button"
                    class="btn"
                    data-test="edit"
                    @click="startField(field)"
                  >
                    {{ t('passport.edit') }}
                  </button>
                  <span v-if="ruleOf(passport, field.path)" class="cap" data-test="rule">{{
                    t(`passport.rule.${ruleOf(passport, field.path)}`)
                  }}</span>
                </span>
                <small v-if="hint(field)">{{ hint(field) }}</small>
              </div>
            </section>
            <section v-if="params.length" class="box" data-test="params">
              <h2>{{ t('passport.section.params') }}</h2>
              <div
                v-for="field in params"
                :key="dotted(field.path)"
                class="f"
                :data-test="`field-${dotted(field.path)}`"
              >
                <span class="k mono">{{ field.path.slice(1).join('.') }}</span>
                <span class="sec">
                  <span class="val mono">{{ valueText(field) }}</span>
                  <CopyButton :text="valueText(field)" />
                  <button
                    v-if="changeable(field)"
                    type="button"
                    class="btn"
                    data-test="edit"
                    @click="startField(field)"
                  >
                    {{ t('passport.edit') }}
                  </button>
                </span>
              </div>
            </section>
            <details v-if="others.length" class="box">
              <summary>{{ t('passport.section.other') }}</summary>
              <div
                v-for="field in others"
                :key="dotted(field.path)"
                class="f"
                :data-test="`field-${dotted(field.path)}`"
              >
                <span class="k mono">{{ word(field) }}</span>
                <span class="sec">
                  <span class="val">{{ valueText(field) }}</span>
                  <button
                    v-if="changeable(field)"
                    type="button"
                    class="btn"
                    data-test="edit"
                    @click="startField(field)"
                  >
                    {{ t('passport.edit') }}
                  </button>
                  <span v-if="ruleOf(passport, field.path)" class="cap" data-test="rule">{{
                    t(`passport.rule.${ruleOf(passport, field.path)}`)
                  }}</span>
                </span>
              </div>
            </details>
          </div>
          <form v-if="editing" class="box form" data-test="field-form" @submit.prevent="saveField">
            <p>
              {{ t('passport.editing') }} <b>{{ word({ path: editing.path, value: null }) }}</b>
            </p>
            <input
              v-if="editing.kind === 'boolean'"
              v-model="editing.checked"
              type="checkbox"
              data-test="field-checked"
            />
            <textarea
              v-else-if="editing.kind === 'json'"
              v-model="editing.text"
              data-test="field-json"
            ></textarea>
            <input
              v-else
              v-model="editing.text"
              :type="editing.kind === 'number' ? 'number' : 'text'"
              data-test="field-text"
            />
            <div class="line">
              <LiveButton look="main" :act="saveField" :disabled="busy" test-id="field-save">
                {{ t('common.save') }}
              </LiveButton>
              <button type="button" class="btn" data-test="field-cancel" @click="editing = null">
                {{ t('common.cancel') }}
              </button>
            </div>
          </form>

          <section class="box">
            <h2>{{ t('passport.secrets') }}</h2>
            <p v-if="passport.secrets.length === 0" class="empty" data-test="no-secrets">
              {{ t('passport.no_secrets') }}
            </p>
            <div data-test="secrets">
              <div
                v-for="item in passport.secrets"
                :key="`${item.stack}.${item.key}`"
                class="f"
                :data-test="`secret-${item.stack}.${item.key}`"
              >
                <!-- changed by DM-246 (V1, the board): as the product names it, with
                     its stack; its state; "replace" -- or its field when empty -->
                <code class="k">{{ item.stack }}.{{ item.key }}</code>
                <span class="sec">
                  <template v-if="item.state === 'empty' && editable">
                    <input
                      type="text"
                      autocomplete="off"
                      spellcheck="false"
                      :aria-label="pathOf(item)"
                      :value="inlineValue(item.stack, item.key)"
                      data-test="inline-value"
                      @input="
                        inlineTyped(item.stack, item.key, ($event.target as HTMLInputElement).value)
                      "
                    />
                    <LiveButton
                      look="main"
                      :act="() => saveInline(item.stack, item.key)"
                      :disabled="busy || inlineValue(item.stack, item.key) === ''"
                      :busy="t('live.saving')"
                      test-id="inline-save"
                      >{{ t('common.save') }}</LiveButton
                    >
                  </template>
                  <template v-else>
                    <!-- DM-310: the value in the open, with "Copy" -->
                    <template v-if="item.value">
                      <span class="val mono" data-test="secret-value-shown">{{ item.value }}</span>
                      <CopyButton :text="item.value" test-id="copy-secret" />
                    </template>
                    <span v-else>{{ t(`passport.state.${item.state}`) }}</span>
                    <button
                      v-if="editable && item.state === 'set'"
                      type="button"
                      class="btn"
                      data-test="replace"
                      @click="startSecret(item.stack, item.key, null)"
                    >
                      {{ t('passport.replace_secret') }}
                    </button>
                  </template>
                </span>
              </div>
              <div
                v-for="part in passport.tls"
                :key="`tls.${part.key}`"
                class="f"
                :data-test="`tls-${part.key}`"
              >
                <span class="k">{{ t(`passport.tls.${part.key}`) }}</span>
                <span class="sec">
                  <template v-if="part.value">
                    <pre class="val mono tls" data-test="tls-value-shown">{{ part.value }}</pre>
                    <CopyButton :text="part.value" test-id="copy-tls" />
                  </template>
                  <span v-else>{{ t(`passport.state.${part.state}`) }}</span>
                  <button
                    v-if="editable"
                    type="button"
                    class="btn"
                    data-test="replace"
                    @click="startSecret('', '', part.key)"
                  >
                    {{ t('passport.replace_secret') }}
                  </button>
                </span>
              </div>
            </div>
            <div v-if="editable" class="grp">
              <button
                type="button"
                class="btn"
                data-test="new-secret"
                @click="startSecret('', '', null)"
              >
                {{ t('passport.new_secret') }}
              </button>
              <!-- DM-268: a new parameter, params.<stack>.<key> -->
              <button type="button" class="btn" data-test="new-param" @click="startParam">
                {{ t('passport.new_param') }}
              </button>
            </div>
            <form v-if="param" class="form" data-test="param-form" @submit.prevent="saveParam">
              <div class="line">
                <select
                  v-model="param.stack"
                  :aria-label="t('passport.stack')"
                  data-test="param-stack"
                >
                  <option v-for="stack in stacks" :key="stack" :value="stack">{{ stack }}</option>
                  <option value="">{{ t('passport.stack_other') }}</option>
                </select>
                <input
                  v-if="param.stack === ''"
                  v-model="param.other"
                  type="text"
                  :placeholder="t('passport.stack')"
                  data-test="param-stack-other"
                />
                <input
                  v-model="param.key"
                  type="text"
                  :placeholder="t('passport.key')"
                  data-test="param-key"
                />
              </div>
              <input
                v-model="param.value"
                type="text"
                autocomplete="off"
                spellcheck="false"
                :placeholder="t('passport.param_value')"
                data-test="param-value"
              />
              <p v-if="paramTaken" class="err" data-test="param-taken">
                {{ t('passport.param_taken', { path: paramPath.join('.') }) }}
              </p>
              <ul v-if="paramRules.length" class="err" data-test="param-rules">
                <li v-for="rule in paramRules" :key="rule">{{ rule }}</li>
              </ul>
              <ApiErrorNote v-else-if="paramError" :error="paramError" />
              <div class="line">
                <LiveButton
                  look="main"
                  :act="saveParam"
                  :disabled="busy || !paramReady"
                  :busy="t('live.saving')"
                  test-id="param-save"
                >
                  {{ t('common.save') }}
                </LiveButton>
                <button type="button" class="btn" data-test="param-cancel" @click="param = null">
                  {{ t('common.cancel') }}
                </button>
              </div>
            </form>
            <form v-if="secret" class="form" data-test="secret-form" @submit.prevent="saveSecret">
              <p v-if="secret.tls">{{ t(`passport.tls.${secret.tls}`) }}</p>
              <p v-else-if="secret.known">
                <code>{{ secret.stack }}.{{ secret.key }}</code>
              </p>
              <div v-else class="line">
                <input
                  v-model="secret.stack"
                  type="text"
                  :placeholder="t('passport.stack')"
                  data-test="stack"
                />
                <input
                  v-model="secret.key"
                  type="text"
                  :placeholder="t('passport.key')"
                  data-test="key"
                />
              </div>
              <textarea
                v-if="secret.tls"
                :value="secret.value"
                autocomplete="off"
                spellcheck="false"
                data-test="secret-value"
                @input="typed(($event.target as HTMLTextAreaElement).value)"
              ></textarea>
              <!-- changed by DM-244, the customer's comfort: plain text while typed -->
              <input
                v-else
                :value="secret.value"
                type="text"
                autocomplete="off"
                spellcheck="false"
                data-test="secret-value"
                @input="typed(($event.target as HTMLInputElement).value)"
              />
              <div class="line">
                <LiveButton
                  look="main"
                  :act="saveSecret"
                  :disabled="busy || secret.value === ''"
                  :busy="t('live.saving')"
                  test-id="secret-save"
                >
                  {{ t('common.save') }}
                </LiveButton>
                <button type="button" class="btn" data-test="secret-cancel" @click="secret = null">
                  {{ t('common.cancel') }}
                </button>
              </div>
            </form>
          </section>

          <div class="actions">
            <span class="mu" data-test="apply-state"
              >{{ t(`passport.apply_state.${passport.apply.state}`) }}
              <template v-if="passport.apply.version !== null">
                · {{ t('passport.version_n', { n: passport.apply.version }) }}</template
              >
            </span>
            <RouterLink
              v-if="passport.apply.state !== 'applied'"
              :to="{ name: 'server', params: { serverId }, query: { apply: '1' } }"
              data-test="to-apply"
              >{{ t('apply.saved') }}</RouterLink
            >
          </div>
        </template>
      </template>
    </template>
  </main>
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
.replace,
.missing {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  margin-bottom: 16px;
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
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  margin-bottom: 16px;
  min-width: 0;
}
.store .scroll {
  overflow-x: auto;
  max-width: 100%;
}
.store table {
  width: 100%;
  border-collapse: collapse;
}
.store td,
.store th {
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
