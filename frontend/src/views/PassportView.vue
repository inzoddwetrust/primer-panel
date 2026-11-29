<script setup lang="ts">
import CopyButton from '../components/CopyButton.vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConfirmBox from '../components/ConfirmBox.vue'
import LiveButton from '../components/LiveButton.vue'
import type { FleetServer } from '../fleet'
import {
  dotted,
  kindOf,
  mayEdit,
  ruleOf,
  short,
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
// typed in, and "apply" queues `update` ("are you sure?" on prod). Read
// once, after an action that went, and by "read again": every reading is a
// fetch of primer-ops. A refusal stays on the screen (no reading after it).
// A secret's value is wiped from the page as its request leaves -- whatever
// the answer, the person types it again.
const props = defineProps<{ serverId: string }>()

const { t, te } = useI18n()
const api = useApi()
const me = useMeStore()
const head = ref<FleetServer | null>(null)
const passport = ref<Passport | null>(null)
const missingServer = ref(false)
const error = ref<unknown>(null)
const busy = ref(false)
const saved = ref<Edited | null>(null)
const queued = ref(false)
const asking = ref(false)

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

function startSecret(stack: string, key: string, tls: 'cert' | 'key' | null): void {
  saved.value = null
  secret.value = { stack, key, tls, known: stack !== '' || tls !== null, value: '' }
}

function saveSecret(): Promise<boolean | null> {
  const edit = secret.value
  if (!edit || !shown(passport.value) || edit.value === '') return Promise.resolve(null)
  const body: Record<string, unknown> = { base: passport.value.base, value: edit.value }
  if (edit.tls !== null) body['tls'] = edit.tls
  else Object.assign(body, { stack: edit.stack, key: edit.key })
  // the value leaves the page with this request: wiped after any answer
  edit.value = ''
  return actThenLoad(async () => {
    saved.value = await api.put<Edited>(apiPath`${base()}/passport/secret`, body)
    secret.value = null
  })
}

function apply(): Promise<boolean | null> {
  if (head.value?.role === 'prod') {
    asking.value = true
    return Promise.resolve(null) // only asked
  }
  return send(false)
}

async function send(confirmed: boolean): Promise<boolean> {
  asking.value = false
  queued.value = false
  return actThenLoad(async () => {
    await api.post(apiPath`${base()}/passport/apply`, { confirmed })
    queued.value = true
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

const others = computed(() =>
  (shown(passport.value) ? passport.value.fields : []).filter(
    (field) => !placed.has(dotted(field.path)) && !dotted(field.path).startsWith('domains.'),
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
  if (dotted(field.path) === 'options' && Array.isArray(field.value)) {
    return field.value
      .map((o) =>
        te(`passport.option.${String(o)}`) ? t(`passport.option.${String(o)}`) : String(o),
      )
      .join(' · ')
  }
  return textOf(field.value)
}

function secretWord(key: string): string {
  return te(`passport.s.${key}`) ? t(`passport.s.${key}`) : key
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
        <LiveButton class="right" :act="load" :disabled="busy" test-id="reread">
          {{ t('passport.reread') }}
        </LiveButton>
      </div>
      <p class="lead">{{ t('passport.lead') }}</p>
      <ApiErrorNote v-if="error" :error="error" />
      <p v-if="saved" class="hint-note ok" data-test="saved">
        {{ t('passport.saved') }} {{ saved.version }}
      </p>
      <p v-if="queued" class="hint-note ok" data-test="queued">{{ t('passport.queued') }}</p>

      <template v-if="passport">
        <p v-if="passport.state === 'absent'" class="hint-note" data-test="state-absent">
          {{ t('passport.absent') }}
        </p>
        <p v-else-if="passport.state === 'file'" class="hint-note" data-test="state-file">
          <span
            ><b>{{ t('passport.file_b') }}</b> {{ t('passport.file') }}</span
          >
        </p>
        <p v-else-if="passport.state === 'damaged'" class="hint-note err" data-test="state-damaged">
          {{ t(`passport.damaged.${passport.reason}`) }}
        </p>
        <div
          v-else-if="passport.state === 'not-recipient'"
          class="hint-note"
          data-test="state-not-recipient"
        >
          <div>
            <b>{{ t('passport.not_recipient') }}</b>
            <div class="link">
              <code id="panel-key" data-test="panel-key">{{ passport.panel_key }}</code>
              <CopyButton
                :text="passport.panel_key"
                target="panel-key"
                :label="t('passport.copy_key')"
                test-id="copy-key"
              />
            </div>
          </div>
        </div>

        <template v-else>
          <p class="cap" data-test="version">
            {{ t('passport.version') }} {{ passport.version }} · {{ t('passport.base') }}
            {{ short(passport.base) }}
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
                <span class="k">{{ secretWord(item.key) }}</span>
                <span class="sec">
                  <span>{{ item.stack }} · {{ t(`passport.state.${item.state}`) }}</span>
                  <button
                    v-if="editable"
                    type="button"
                    class="btn"
                    data-test="replace"
                    @click="startSecret(item.stack, item.key, null)"
                  >
                    {{ t('passport.replace') }}
                  </button>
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
                  <span>{{ t(`passport.state.${part.state}`) }}</span>
                  <button
                    v-if="editable"
                    type="button"
                    class="btn"
                    data-test="replace"
                    @click="startSecret('', '', part.key)"
                  >
                    {{ t('passport.replace') }}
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
            </div>
            <form v-if="secret" class="form" data-test="secret-form" @submit.prevent="saveSecret">
              <p v-if="secret.tls">{{ t(`passport.tls.${secret.tls}`) }}</p>
              <p v-else-if="secret.known">{{ secretWord(secret.key) }} · {{ secret.stack }}</p>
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
                v-model="secret.value"
                autocomplete="off"
                spellcheck="false"
                data-test="secret-value"
              ></textarea>
              <input
                v-else
                v-model="secret.value"
                type="password"
                autocomplete="new-password"
                data-test="secret-value"
              />
              <div class="line">
                <LiveButton
                  look="main"
                  :act="saveSecret"
                  :disabled="busy || secret.value === ''"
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
              <template v-if="passport.apply.commit">
                · {{ short(passport.apply.commit) }}</template
              >
            </span>
            <LiveButton v-if="editable" look="main" :act="apply" :disabled="busy" test-id="apply">
              {{ t('passport.apply') }}
            </LiveButton>
          </div>
          <ConfirmBox
            v-if="asking"
            :message="t('passport.sure')"
            :act="() => send(true)"
            @cancel="asking = false"
          />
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
</style>
