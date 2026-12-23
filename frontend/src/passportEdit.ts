// The keys of a server's passport, edited one at a time (DM-328: on the
// server's page, each in the card of its component; moved here from the
// passport's page, whose edits these were -- DM-158, DM-246, DM-268, DM-310,
// DM-323). One state for the page: the passport as the API gives it, what the
// version of its `product.ref` declares (`declared`), the window of a field,
// of a secret, of a new parameter, the removal asked. Every edit is asked on
// the version read (`base`): a change made meanwhile is refused (409), the
// person reads again -- one key's edit never overwrites another's.

import { computed, inject, ref, type ComputedRef, type InjectionKey, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, useApi } from './api/client'
import { apiPath } from './api/paths'
import { codeText } from './codes'
import { draftOf, dropDraft, keepDraft } from './drafts'
import {
  askOf,
  dotted,
  goesOn,
  kindOf,
  shown,
  textOf,
  unread,
  valueOf,
  wanted,
  type Check,
  type Declared,
  type DeclaredFact,
  type Edited,
  type Field,
  type Kind,
  type Passport,
  type Wanted,
} from './passport'

export interface FieldEdit {
  path: string[]
  kind: Kind
  text: string
  checked: boolean
}

export interface SecretEdit {
  stack: string
  key: string
  tls: 'cert' | 'key' | null
  known: boolean
  value: string
}

// DM-268: a new parameter -- the stacks the passport names already, or
// another typed; DM-323: one the version declares, its stack and key fixed;
// DM-328: one asked in a stack's card, its stack fixed.
export interface NewParam {
  stack: string
  other: string
  key: string
  value: string
  fixed?: boolean
  stackFixed?: boolean
}

export interface PassportEdit {
  serverId: string
  passport: Ref<Passport | null>
  declared: Ref<Declared | null>
  fact: ComputedRef<DeclaredFact | null>
  lacking: ComputedRef<Wanted[]>
  notRead: ComputedRef<string[]>
  productRef: ComputedRef<string | null>
  checks: ComputedRef<Check[]>
  stacks: ComputedRef<string[]>
  editable: ComputedRef<boolean>
  busy: Ref<boolean>
  error: Ref<unknown>
  saved: Ref<Edited | null>
  editing: Ref<FieldEdit | null>
  secret: Ref<SecretEdit | null>
  param: Ref<NewParam | null>
  paramError: Ref<unknown>
  paramPath: ComputedRef<string[]>
  paramTaken: ComputedRef<boolean>
  paramReady: ComputedRef<boolean>
  paramRules: ComputedRef<string[]>
  removing: Ref<{ path: string } | null>
  load: () => Promise<boolean>
  startField: (field: Field) => void
  saveField: () => Promise<boolean | null>
  startSecret: (stack: string, key: string, tls: 'cert' | 'key' | null, known?: boolean) => void
  typed: (value: string) => void
  saveSecret: () => Promise<boolean | null>
  putSecret: (stack: string, key: string, value: string) => Promise<boolean>
  valueOfSecret: (stack: string, key: string) => string | null
  putField: (path: string[], value: unknown) => Promise<boolean>
  valueOfField: (path: string[]) => unknown
  startParam: (stack?: string) => void
  saveParam: () => Promise<boolean>
  toggleCheck: (check: Check) => Promise<boolean>
  optionsNow: () => string[]
  putOptions: (options: string[]) => Promise<boolean>
  setWanted: (item: Wanted) => Promise<boolean>
  remove: () => Promise<boolean>
  stop: () => void
  wantDeclared: () => void
}

export const PASSPORT_EDIT: InjectionKey<PassportEdit> = Symbol('passport-edit')
// DM-344: "Edit" of the role -- the owner's alone (DM-158, DM-221): given by
// the passport's tab when the person may change it
export const ROLE_OPEN: InjectionKey<{ may: ComputedRef<boolean>; open: () => void }> =
  Symbol('role-open')

export function usePassportEdit(): PassportEdit {
  const found = inject(PASSPORT_EDIT)
  if (!found) throw new Error('the passport of the page is not provided')
  return found
}

const READ_AGAIN_MS = 5000

export function createPassportEdit(serverId: string, mayEdit: ComputedRef<boolean>): PassportEdit {
  const { t, locale } = useI18n()
  const api = useApi()
  const passport = ref<Passport | null>(null)
  const declared = ref<Declared | null>(null)
  const busy = ref(false)
  const error = ref<unknown>(null)
  const saved = ref<Edited | null>(null)
  const editing = ref<FieldEdit | null>(null)
  const secret = ref<SecretEdit | null>(null)
  const param = ref<NewParam | null>(null)
  const paramError = ref<unknown>(null)
  const removing = ref<{ path: string } | null>(null)
  let reading: ReturnType<typeof setTimeout> | null = null

  const base = () => apiPath`/api/v1/servers/${serverId}`
  const editable = computed(() => mayEdit.value && shown(passport.value))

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

  // The passport read again; a reading that fails leaves the cards without
  // keys -- the page stands (its components are its own).
  async function load(): Promise<boolean> {
    try {
      passport.value = await api.get<Passport>(apiPath`${base()}/passport`)
    } catch {
      passport.value = null
      return false
    }
    if (wanting) void loadDeclared()
    return true
  }

  // DM-328: what the version declares, read once a card is opened
  let wanting = false
  function wantDeclared(): void {
    if (wanting) return
    wanting = true
    if (passport.value !== null) void loadDeclared()
  }

  async function actThenLoad(run: () => Promise<unknown>): Promise<boolean> {
    if (!(await act(run))) return false
    return load()
  }

  // --- DM-323: what the version of the passport's `product.ref` declares;
  // not read yet -- the Panel queues the reading and asks again until it is
  const productRef = computed(() => {
    const found = passport.value
    if (!shown(found)) return null
    const value = found.fields.find((field) => dotted(field.path) === 'product.ref')?.value
    return typeof value === 'string' && value !== '' ? value : null
  })

  // DM-380: a ref asked `fresh` once a page -- the page's opening (a save
  // that loads the passport again asks nothing anew)
  const opened = new Set<string>()

  async function loadDeclared(): Promise<void> {
    if (reading !== null) clearTimeout(reading)
    reading = null
    const ref = productRef.value
    if (ref === null) {
      declared.value = null
      return
    }
    const opening = !opened.has(ref)
    opened.add(ref)
    try {
      const asked = askOf(ref, opening, declared.value)
      // the fact held stays on the page while it is read anew
      declared.value = await api.post<Declared>(apiPath`${base()}/declared`, asked)
    } catch {
      declared.value = null // the page stands without it
      return
    }
    if (goesOn(declared.value)) {
      reading = setTimeout(() => void loadDeclared(), READ_AGAIN_MS)
    }
  }

  function stop(): void {
    if (reading !== null) clearTimeout(reading)
    reading = null
  }

  const fact = computed(() => (declared.value?.state === 'read' ? declared.value.fact : null))
  const lacking = computed(() =>
    shown(passport.value) && fact.value ? wanted(passport.value, fact.value) : [],
  )
  const notRead = computed(() =>
    shown(passport.value) && fact.value ? [...unread(passport.value, fact.value)] : [],
  )
  const checks = computed((): Check[] =>
    shown(passport.value) ? (passport.value.checks ?? []) : [],
  )

  // --- a field ---------------------------------------------------------------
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
    const found = passport.value
    if (!edit || !shown(found)) return Promise.resolve(null)
    let value: unknown
    try {
      // v-model of an input of type number gives a number: the text, always
      value = valueOf(edit.kind, String(edit.text), edit.checked)
    } catch {
      error.value = new ApiError(0, 'invalid', t('passport.bad_json'), null)
      return Promise.resolve(false)
    }
    const body = { base: found.base, path: edit.path, value }
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, body)
      editing.value = null
    })
  }

  // --- a secret (DM-246, B3: the typed value kept in the tab until saved) -----
  function draftKey(stack: string, key: string, tls: 'cert' | 'key' | null): string {
    return `${serverId}:${tls === null ? `${stack}.${key}` : `tls.${tls}`}`
  }

  // DM-328: a new secret of a stack's card -- its stack given, still typed
  function startSecret(
    stack: string,
    key: string,
    tls: 'cert' | 'key' | null,
    known = stack !== '' || tls !== null,
  ): void {
    saved.value = null
    error.value = null
    const value = draftOf(draftKey(stack, key, tls))
    secret.value = { stack, key, tls, known, value }
  }

  function typed(value: string): void {
    const edit = secret.value
    if (!edit) return
    edit.value = value
    keepDraft(draftKey(edit.stack, edit.key, edit.tls), value)
  }

  function saveSecret(): Promise<boolean | null> {
    const edit = secret.value
    const found = passport.value
    if (!edit || !shown(found) || edit.value === '') return Promise.resolve(null)
    const body: Record<string, unknown> = { base: found.base, value: edit.value }
    if (edit.tls !== null) body['tls'] = edit.tls
    else Object.assign(body, { stack: edit.stack, key: edit.key })
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/secret`, body)
      dropDraft(draftKey(edit.stack, edit.key, edit.tls))
      secret.value = null
    })
  }

  // DM-328: a secret's value saved as given (a row of a dictionary): on the
  // version read; the window stays open.
  async function putSecret(stack: string, key: string, value: string): Promise<boolean> {
    const found = passport.value
    if (!shown(found)) return false
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/secret`, {
        base: found.base,
        stack,
        key,
        value,
      })
    })
  }

  // DM-328 fix: a parameter's value saved as given (a row of a dictionary):
  // on the version read; the window stays open.
  async function putField(path: string[], value: unknown): Promise<boolean> {
    const found = passport.value
    if (!shown(found)) return false
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, {
        base: found.base,
        path,
        value,
      })
    })
  }

  function valueOfField(path: string[]): unknown {
    const found = passport.value
    if (!shown(found)) return undefined
    return found.fields.find((field) => dotted(field.path) === dotted(path))?.value
  }

  function valueOfSecret(stack: string, key: string): string | null {
    const found = passport.value
    if (!shown(found)) return null
    return found.secrets.find((s) => s.stack === stack && s.key === key)?.value ?? null
  }

  // --- DM-268: a new parameter ------------------------------------------------
  const stacks = computed(() => {
    const found = passport.value
    if (!shown(found)) return []
    const named = found.fields
      .filter((field) => field.path[0] === 'params' && field.path.length === 3)
      .map((field) => field.path[1] ?? '')
    return [...new Set([...named, ...found.secrets.map((item) => item.stack)])]
      .filter(Boolean)
      .sort()
  })

  function startParam(stack?: string): void {
    saved.value = null
    paramError.value = null
    param.value =
      stack === undefined
        ? { stack: stacks.value[0] ?? '', other: '', key: '', value: '' }
        : { stack, other: '', key: '', value: '', stackFixed: true }
  }

  const paramPath = computed(() => {
    const form = param.value
    if (!form) return []
    if (form.fixed) return ['params', form.stack, form.key]
    return ['params', form.stack === '' ? form.other.trim() : form.stack, form.key.trim()]
  })

  // a key the screen sees at the stack already is no new one -- "Edit"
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
      ([, path, code]) =>
        codeText(locale.value, 'passport/' + code, { path }) ?? `${path} [${code}]`,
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

  // --- DM-323 (FIX2 DM-309): the checks of the machine, each a switch ---------
  async function toggleCheck(check: Check): Promise<boolean> {
    const found = passport.value
    if (!shown(found)) return false
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, {
        base: found.base,
        path: ['policies', 'checks', check.name],
        value: check.on ? 'off' : 'on',
      })
    })
  }

  // --- the options: one field, a list --------------------------------------
  function optionsNow(): string[] {
    const found = passport.value
    const value = shown(found)
      ? found.fields.find((field) => dotted(field.path) === 'options')?.value
      : null
    return Array.isArray(value) ? value.map((o) => String(o)) : []
  }

  async function putOptions(options: string[]): Promise<boolean> {
    const found = passport.value
    if (!shown(found)) return false
    return actThenLoad(async () => {
      saved.value = await api.put<Edited>(apiPath`${base()}/passport/field`, {
        base: found.base,
        path: ['options'],
        value: options,
      })
    })
  }

  // "Set" of a field the version declares: its own window.
  async function setWanted(item: Wanted): Promise<boolean> {
    saved.value = null
    const [, a = '', b = ''] = item.path
    if (item.kind === 'option') return putOptions([...optionsNow(), a])
    if (item.kind === 'secret') startSecret(a, b, null)
    else if (item.kind === 'param') {
      paramError.value = null
      param.value = { stack: a, other: '', key: b, value: '', fixed: true }
    } else editing.value = { path: item.path, kind: 'string', text: '', checked: false }
    return true
  }

  // "Remove" of a field the version does not read -- asked in a window first.
  async function remove(): Promise<boolean> {
    const found = passport.value
    const path = removing.value?.path
    if (!shown(found) || !path) return false
    const parts = path.split('.')
    const ok =
      parts[0] === 'options'
        ? await putOptions(optionsNow().filter((o) => o !== parts.slice(1).join('.')))
        : await actThenLoad(async () => {
            saved.value = await api.post<Edited>(apiPath`${base()}/passport/remove`, {
              base: found.base,
              path: parts,
            })
          })
    removing.value = null
    return ok
  }

  return {
    serverId,
    passport,
    declared,
    fact,
    lacking,
    notRead,
    productRef,
    checks,
    stacks,
    editable,
    busy,
    error,
    saved,
    editing,
    secret,
    param,
    paramError,
    paramPath,
    paramTaken,
    paramReady,
    paramRules,
    removing,
    load,
    startField,
    saveField,
    startSecret,
    typed,
    saveSecret,
    putSecret,
    valueOfSecret,
    putField,
    valueOfField,
    startParam,
    saveParam,
    toggleCheck,
    optionsNow,
    putOptions,
    setWanted,
    remove,
    stop,
    wantDeclared,
  }
}
