<script setup lang="ts">
// DM-344: the window "Update" of the product or of one part, by the approved
// mock-up ("Update 2", "Update 3", "Update 5"). A list of versions -- the
// newest chosen, the one that runs said so, on a test server the newest of
// its branch; for the product, what comes with the version (its `declared`,
// read only here and on the passport's tab -- Р4) and a part it would put
// back, warned in yellow with "Keep X"; the button says the version. Pressed,
// the same window shows the update going -- its steps in words -- and may be
// hidden: the card shows how far it is. `product.ref`, "Change" and a
// separate "Apply" are never shown.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import ApiErrorNote from './ApiErrorNote.vue'
import ModalWindow from './ModalWindow.vue'
import type { Declared } from '../passport'
import { comesWith, stepNow, type Choice, type DeclaredService, type Going } from '../updates'
import { stepWord } from '../words'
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
}>()
const emit = defineEmits<{ close: []; go: [{ version: string; keep: string[] }] }>()
const { t, locale } = useI18n()
const api = useApi()

const chosen = ref(
  props.choices.find((c) => c.note === 'newest')?.value ?? props.choices[0]?.value ?? '',
)
const current = computed(() => props.choices.find((c) => c.note === 'current')?.value ?? null)

// --- what comes with the version: its `declared`, asked for here ---------------
const READ_AGAIN_MS = 5000
const read = new Map<string, Declared>()
const declared = ref<Declared | null>(null)
let again: ReturnType<typeof setTimeout> | undefined

async function readDeclared(ref_: string): Promise<void> {
  clearTimeout(again)
  const kept = read.get(ref_)
  if (kept && kept.state === 'read') {
    declared.value = kept
    return
  }
  try {
    const found = await api.post<Declared>(apiPath`/api/v1/servers/${props.serverId}/declared`, {
      ref: ref_,
    })
    read.set(ref_, found)
    if (chosen.value !== ref_) return
    declared.value = found
    if (found.state === 'reading') again = setTimeout(() => void readDeclared(ref_), READ_AGAIN_MS)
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
  if (choice.note === 'newest') return t('update.newest')
  if (choice.note === 'current') {
    return props.kind === 'part'
      ? t('update.part_now', { product: props.product })
      : t('update.now')
  }
  // the box's mirror holds newer code of the branch than runs (DM-238)
  return choice.fresh ? t('comp.product.behind') : t('update.branch_note')
}

function titleOf(choice: Choice): string {
  return choice.note === 'branch' ? t('update.branch', { branch: choice.value }) : choice.value
}

// --- the update going (mock-up "Update 3") ------------------------------------
const now = computed(() => (props.going ? stepNow(props.going.steps) : null))
// the reason of a stop in one phrase: its code in words
const reason = computed(() => {
  const ended = props.going?.result
  if (!ended || ended.code === null) return t('update.no_reason')
  return codeText(locale.value, ended.code, ended.params) ?? ended.code
})
const title = computed(() =>
  props.going
    ? t('update.going_title', { name: props.going.subject, to: props.going.to })
    : t('update.title', { name: props.subject }),
)
</script>

<template>
  <ModalWindow :title="title" test-id="update-window" @close="emit('close')">
    <div v-if="going" class="mb" data-test="update-going">
      <ol class="steps" data-test="update-steps">
        <li
          v-for="(step, at) in going.steps"
          :key="step.key"
          :class="step.state"
          :data-test="`update-step-${step.name}`"
        >
          <span class="mark">{{
            step.state === 'done' ? '✓' : step.state === 'failed' ? '!' : at + 1
          }}</span>
          <span class="w">{{ stepWord(step.name, locale) }}</span>
          <span v-if="step.state === 'now'" class="mu">{{ t('update.step_now') }}</span>
        </li>
      </ol>
      <p v-if="!going.steps.length && !going.result" class="mu" data-test="update-waits">
        <span class="spin small"></span> {{ t('update.waits') }}
      </p>
      <p v-if="now" class="sr" data-test="update-now">{{ stepWord(now.name, locale) }}</p>
      <p v-if="!going.result" class="mu">{{ t('update.may_hide') }}</p>
      <!-- how it ended: done, nothing new, or stopped with its reason -->
      <p v-else-if="going.result.look === 'done'" class="ok" data-test="update-done">
        ✓ {{ t('update.done') }}
      </p>
      <p v-else-if="going.result.look === 'nothing'" class="ok" data-test="update-nothing-new">
        {{ t('update.nothing_new', { version: going.to }) }}
      </p>
      <div v-else class="hint-note err" data-test="update-stopped">
        <b>{{ t('update.stopped', { to: going.to }) }}</b>
        <p>{{ t('update.nothing_changed', { version: going.from ?? '' }) }}</p>
        <p data-test="update-reason">{{ reason }}</p>
      </div>
    </div>
    <div v-else class="mb">
      <div class="choices" role="radiogroup">
        <label
          v-for="choice in choices"
          :key="choice.value"
          class="choice"
          :class="{ on: chosen === choice.value }"
          :data-test="`version-${choice.note}`"
        >
          <input v-model="chosen" type="radio" name="version" :value="choice.value" />
          <span>
            <b>{{ titleOf(choice) }}</b>
            <small class="mu">{{ noteOf(choice) }}</small>
          </span>
        </label>
      </div>

      <template v-if="kind === 'product' && comes && chosen !== current">
        <p class="cap">{{ t('update.comes') }}</p>
        <div class="comes" data-test="update-comes">
          <p v-for="row in comes.changes" :key="row.stack" :data-test="`comes-${row.stack}`">
            <b>{{ row.stack }}</b>
            <span class="mono">{{ row.from ?? '—' }} → {{ row.to }}</span>
          </p>
          <p v-for="stack in comes.stay" :key="stack" :data-test="`comes-${stack}`">
            <b>{{ stack }}</b>
            <span class="mu">{{ t('update.stays') }}</span>
          </p>
        </div>
        <div
          v-for="back in comes.back"
          :key="back.stack"
          class="hint-note warn"
          role="alert"
          :data-test="`update-back-${back.stack}`"
        >
          <b>{{ t('update.back', { name: back.stack, from: back.from, to: back.to }) }}</b>
          <p>{{ t('update.back_why', { name: back.stack, version: chosen }) }}</p>
          <label v-if="keepable" class="keep">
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
      <p v-if="kind === 'part'" class="mu" data-test="update-part-only">
        {{ t('update.part_only', { name: subject, product }) }}
      </p>
      <ApiErrorNote v-if="error" :error="error" />
    </div>
    <div class="mf">
      <template v-if="going">
        <button type="button" class="btn" data-test="update-hide" @click="emit('close')">
          {{ t('update.hide') }}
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
              : t('update.go', { version: chosen })
          }}
        </button>
      </template>
    </div>
  </ModalWindow>
</template>

<style scoped>
.choices {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.choice {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--bd);
  border-radius: 8px;
  cursor: pointer;
}
.choice.on {
  border-color: var(--ac);
  background: color-mix(in srgb, var(--ac) 12%, transparent);
}
.choice span {
  display: flex;
  flex-direction: column;
}
.comes p {
  display: flex;
  justify-content: space-between;
  margin: 4px 0;
}
.keep {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}
.steps {
  list-style: none;
  padding: 0;
  margin: 0;
}
.steps li {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 6px 0;
}
.steps .mark {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  background: var(--bd);
}
.steps li.done .mark {
  background: var(--ok);
  color: var(--bg);
}
.steps li.now .mark {
  background: var(--main);
  color: var(--on-main);
}
.steps li.failed .mark {
  background: var(--err);
  color: var(--on-main);
}
.ok {
  color: var(--ok);
}
.steps .w {
  flex: 1;
}
.sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
}
</style>
