<script setup lang="ts">
// DM-344: the window "Update" of the product or of one part, by the approved
// mock-up ("Update 2", "Update 3", "Update 5") -- changed by FIX DM-344: its
// look is the mock-up's word for word, every name in it the server's. A list of versions -- the
// newest chosen, the one that runs said so, on a test server the newest of
// its branch; for the product, what comes with the version (its `declared`,
// read only here and on the passport's tab -- Р4) and a part it would put
// back, warned in yellow with "Keep X"; the button says the version. Pressed,
// the same window shows the update going -- its steps in words -- and may be
// hidden: the card shows how far it is. `product.ref`, "Change" and a
// separate "Apply" are never shown.
// Changed by DM-235: each row with its moment (a release -- its tag set; what
// runs -- its commit made; the branch -- its newest commit); the row chosen
// first is the choices' (`chosen`); a release older than what runs is said
// in yellow and its button is "Go back to"; with no app of the Panel on the
// repository, who installs it and the link, the server's versions below.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import ModalWindow from './ModalWindow.vue'
import { askOf, goesOn, whyOf, type Declared } from '../passport'
import {
  comesWith,
  progressOf,
  stepNow,
  type Choice,
  type DeclaredService,
  type Going,
} from '../updates'
import { stepWord } from '../words'
import { dayAndTime, length } from '../when'
import { codeText } from '../codes'

const props = defineProps<{
  serverId: string
  // the stack updated -- the product's, or one part's
  subject: string
  kind: 'product' | 'part'
  // the product's stack: what a part follows
  product: string
  role: string
  choices: Choice[]
  going: Going | null
  error: unknown
  // a press of Update going -- the button waits
  starting: boolean
  // DM-235: the Panel's GitHub app is not on the repository -- who installs it
  install?: { repo: string; account: string; url: string } | null
}>()
const emit = defineEmits<{ close: []; go: [{ version: string; keep: string[] }] }>()
const { t, locale } = useI18n()
const api = useApi()

const chosen = ref(props.choices.find((c) => c.chosen)?.value ?? props.choices[0]?.value ?? '')
const current = computed(() => props.choices.find((c) => c.note === 'current')?.value ?? null)
// DM-235: the chosen release is older code than what runs
const back = computed(() => props.choices.find((c) => c.value === chosen.value)?.older === true)

// --- what comes with the version: its `declared`, asked for here ---------------
const READ_AGAIN_MS = 5000
const read = new Map<string, Declared>()
const declared = ref<Declared | null>(null)
let again: ReturnType<typeof setTimeout> | undefined

// DM-380: a branch chosen is read anew once a window (`fresh`), and that
// reading followed; what is kept is a reading that ended
const opened = new Set<string>()

async function readDeclared(ref_: string): Promise<void> {
  clearTimeout(again)
  const kept = read.get(ref_)
  if (kept && kept.state === 'read' && !goesOn(kept)) {
    declared.value = kept
    return
  }
  const opening = !opened.has(ref_)
  opened.add(ref_)
  try {
    const found = await api.post<Declared>(
      apiPath`/api/v1/servers/${props.serverId}/declared`,
      askOf(ref_, opening, kept ?? null),
    )
    read.set(ref_, found)
    if (chosen.value !== ref_) return
    declared.value = found
    if (goesOn(found)) again = setTimeout(() => void readDeclared(ref_), READ_AGAIN_MS)
  } catch {
    if (chosen.value === ref_) declared.value = null // the window stands without it
  }
}

watch(
  chosen,
  (value) => {
    declared.value = null
    if (props.kind === 'product' && value !== '' && value !== current.value)
      void readDeclared(value)
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(again))

const services = computed((): DeclaredService[] | null | undefined => {
  const fact = declared.value?.state === 'read' ? declared.value.fact : null
  // none said (a box before 0.1.32: absent or null) -- no block (Р6)
  const found = fact?.services
  return found ? found.filter((s) => s.stack !== props.product) : found
})
const comes = computed(() => comesWith(services.value))

// "Keep X": on a test server a part goes on with what stands (its version in
// the passport); chosen by default -- its data can't go back.
const keep = ref<Record<string, boolean>>({})
function kept(stack: string): boolean {
  return keep.value[stack] ?? true
}
const keepable = computed(() => props.role === 'test')

function go(): void {
  const keepNow = keepable.value
    ? (comes.value?.back ?? []).filter((b) => kept(b.stack)).map((b) => b.stack)
    : []
  emit('go', { version: chosen.value, keep: keepNow })
}

function noteOf(choice: Choice): string {
  const at = choice.at ? ` · ${dayAndTime(choice.at, t, locale.value)}` : ''
  if (choice.note === 'newest') {
    if (props.kind === 'part') return t('update.newest')
    // DM-235: with no dates a release against a commit is not called newer
    return (choice.older === null ? t('update.release') : t('update.newest_release')) + at
  }
  if (choice.note === 'current') {
    return props.kind === 'part'
      ? t('update.part_now', { product: props.product })
      : t('update.now') + at
  }
  // DM-235: the branch's newest commit, as the repository has it now
  if (choice.commit) return `${choice.commit}${at}`
  // the box's mirror holds newer code of the branch than runs (DM-238)
  return choice.fresh ? t('comp.product.behind') : t('update.branch_note')
}

function titleOf(choice: Choice): string {
  return choice.note === 'branch' ? t('update.branch', { branch: choice.value }) : choice.value
}

// --- the update going (mock-up "Update 3") ------------------------------------
const now = computed(() => (props.going ? stepNow(props.going.steps) : null))
const progress = computed(() => (props.going ? progressOf(props.going.steps) : null))
// the reason of a stop in one phrase: its code in words
const reason = computed(() => {
  const ended = props.going?.result
  if (!ended || ended.code === null) return t('update.no_reason')
  return codeText(locale.value, ended.code, ended.params) ?? ended.code
})
const title = computed(() =>
  props.going
    ? props.going.to
      ? t('update.going_title', { name: props.going.subject, to: props.going.to })
      : t('update.going_plain', { name: props.going.subject })
    : t('update.title', { name: props.subject }),
)
</script>

<template>
  <ModalWindow :title="title" test-id="update-window" @close="emit('close')">
    <template v-if="going">
      <div
        v-if="!going.result"
        class="bar"
        :class="{ unsure: progress === null }"
        role="progressbar"
        :aria-label="t('update.card_going')"
        :aria-valuenow="progress === null ? undefined : Math.round(progress * 100)"
        data-test="update-bar"
      >
        <i :style="progress === null ? undefined : { width: `${Math.round(progress * 100)}%` }"></i>
      </div>
      <div class="mb" data-test="update-going">
        <ol v-if="going.steps.length" class="usteps" data-test="update-steps">
          <li
            v-for="(step, at) in going.steps"
            :key="step.key"
            :class="step.state"
            :data-test="`update-step-${step.name}`"
          >
            <span class="mark">{{
              step.state === 'done' ? '✓' : step.state === 'failed' ? '!' : (step.index ?? at + 1)
            }}</span>
            <span class="w">{{ stepWord(step.name, locale) }}</span>
            <span v-if="step.state === 'now'" class="tm">{{ t('update.step_now') }}</span>
            <span v-else-if="step.took !== undefined" class="tm" data-test="update-step-took">{{
              length(step.took, t)
            }}</span>
          </li>
        </ol>
        <p v-if="!going.steps.length && !going.result" class="fine" data-test="update-waits">
          <span class="spin small"></span> {{ t('update.waits') }}
        </p>
        <p v-if="now" class="sr" data-test="update-now">{{ stepWord(now.name, locale) }}</p>
        <p v-if="!going.result" class="fine">{{ t('update.may_hide') }}</p>
        <!-- how it ended: done, nothing new, or stopped with its reason -->
        <p v-else-if="going.result.look === 'done'" class="good" data-test="update-done">
          ✓ {{ t('update.done') }}
        </p>
        <p v-else-if="going.result.look === 'nothing'" class="good" data-test="update-nothing-new">
          {{ t('update.nothing_new', { version: going.to }) }}
        </p>
        <div v-else class="rbox" data-test="update-stopped">
          <b>{{ going.to ? t('update.stopped', { to: going.to }) : t('update.stopped_plain') }}</b>
          <p>{{ t('update.nothing_changed', { version: going.from ?? '' }) }}</p>
          <p class="why" data-test="update-reason">{{ reason }}</p>
        </div>
      </div>
    </template>
    <div v-else class="mb">
      <div v-if="install" class="ybox" role="alert" data-test="update-install">
        <b>{{ t('update.no_app', { repo: install.repo }) }}</b>
        <p>{{ t('update.no_app_who', { account: install.account }) }}</p>
        <p>
          <a :href="install.url" target="_blank" rel="noopener noreferrer">{{
            t('update.no_app_link')
          }}</a>
        </p>
      </div>
      <div v-if="choices.length" class="vlist" role="radiogroup">
        <label
          v-for="choice in choices"
          :key="choice.value"
          :class="{ on: chosen === choice.value }"
          :data-test="`version-${choice.note}`"
        >
          <input v-model="chosen" type="radio" name="version" :value="choice.value" />
          <span>
            <b>{{ titleOf(choice) }}</b>
            <small>{{ noteOf(choice) }}</small>
          </span>
        </label>
      </div>
      <p v-else class="fine" data-test="update-no-versions">{{ t('update.no_versions') }}</p>
      <div v-if="back" class="ybox" data-test="update-older">
        <b>{{ t('update.older') }}</b>
      </div>

      <!-- DM-380: a branch read anew -- what comes is of its last reading while
           it goes; one that did not go says why; the new one -- no mark -->
      <template v-if="kind === 'product' && chosen !== current && declared?.again">
        <p v-if="declared.again.state === 'reading'" class="fine" data-test="update-again">
          <span class="spin small"></span>
          {{ t('update.read_anew', { ref: declared.ref }) }}
        </p>
        <p
          v-else-if="declared.again.state === 'failed'"
          class="fine"
          data-test="update-again-failed"
        >
          {{
            t('update.read_anew_failed', {
              ref: declared.ref,
              why: whyOf(declared.again.why, t, locale),
            })
          }}
        </p>
      </template>
      <template v-if="kind === 'product' && comes && chosen !== current">
        <div
          v-if="comes.changes.length || comes.stay.length"
          class="comes"
          data-test="update-comes"
        >
          <span class="cap">{{ t('update.comes') }}</span>
          <p v-for="row in comes.changes" :key="row.stack" :data-test="`comes-${row.stack}`">
            {{ row.stack }} <b>{{ row.from ?? '—' }}</b> → <b>{{ row.to }}</b>
          </p>
          <p v-for="stack in comes.stay" :key="stack" :data-test="`comes-${stack}`">
            {{ stack }} — {{ t('update.stays') }}
          </p>
        </div>
        <div
          v-for="back in comes.back"
          :key="back.stack"
          class="ybox"
          role="alert"
          :data-test="`update-back-${back.stack}`"
        >
          <b>{{ t('update.back', { name: back.stack, from: back.from, to: back.to }) }}</b>
          <p>{{ t('update.back_why', { name: back.stack, version: chosen }) }}</p>
          <label v-if="keepable">
            <input
              type="checkbox"
              :checked="kept(back.stack)"
              :data-test="`keep-${back.stack}`"
              @change="keep = { ...keep, [back.stack]: !kept(back.stack) }"
            />
            {{ t('update.keep', { name: back.stack, version: back.from }) }}
          </label>
        </div>
      </template>
      <template v-if="kind === 'part'">
        <p data-test="update-part-only">{{ t('update.part_only', { name: subject, product }) }}</p>
        <div class="gbox">
          <b>{{ t('update.part_ahead') }}</b>
          <span>{{ t('update.part_follows', { name: subject, product }) }}</span>
        </div>
      </template>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <template v-if="going">
        <button type="button" class="btn" data-test="update-hide" @click="emit('close')">
          {{ going.result ? t('common.close') : t('update.hide') }}
        </button>
      </template>
      <template v-else>
        <button type="button" class="btn" data-test="update-cancel" @click="emit('close')">
          {{ t('common.cancel') }}
        </button>
        <button
          type="button"
          class="btn main"
          :disabled="starting || chosen === '' || chosen === current"
          data-test="update-go"
          @click="go"
        >
          {{
            kind === 'part'
              ? t('update.go_part', { name: subject, version: chosen })
              : back
                ? t('update.go_back', { version: chosen })
                : t('update.go', { version: chosen })
          }}
        </button>
      </template>
    </div>
  </ModalWindow>
</template>
