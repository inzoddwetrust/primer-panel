<script setup lang="ts">
import ApiErrorNote from './ApiErrorNote.vue'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { httpsPage, waitsUntil, type KeyWait } from '../run'
import { dayAndTime } from '../when'

// A run waiting for a key to a repository (DM-159): the public key -- no
// secret, shown to everybody who sees the server -- the page of the
// repository's deploy keys when the machine named one (a GitHub address), with
// which rights, until when; and how it stands. With `serverId` (the card) it
// leads to its run as well. Changed by DM-221: the mockup
// "Ожидание ключа" the owner approved -- a note in the colour of its state,
// the key in its frame with "copy", the page as the main button. Changed by
// DM-377 (the owner's word 23.12): the box looks at the key when the person
// says so -- `check` asks it, "Check the key" on the run's page (changed by
// DM-235: on the card too, the same press); `focus` -- a wait that comes is
// brought to the person's eyes, its "copy" focused.
const props = defineProps<{
  wait: KeyWait
  serverId?: string
  // whether the key works; words -- the press reached no wait, and why
  check?: () => Promise<boolean | string>
  focus?: boolean
}>()
const { t, locale } = useI18n()
const root = ref<HTMLElement | null>(null)

function focusOn(test: string): void {
  root.value?.querySelector<HTMLElement>(`[data-test="${test}"]`)?.focus()
}

// A key to add needs the person: each new one is shown and its "copy" focused.
async function call(): Promise<void> {
  if (!props.focus || props.wait.state !== 'waiting') return
  await nextTick()
  root.value?.scrollIntoView?.({ block: 'center' })
  focusOn('key-copy')
}
onMounted(() => void call())
watch(
  () => [props.wait.repo, props.wait.at, props.wait.state].join(' '),
  () => void call(),
)

// The button is off while the box looks, and an inactive button loses the
// focus: it gets it back, to be pressed again.
const checkError = ref<unknown>(null)
const unheard = ref<string | null>(null)
async function looked(): Promise<boolean> {
  checkError.value = null
  unheard.value = null
  try {
    const said = await props.check?.()
    if (typeof said === 'string') unheard.value = said
    return said === true
  } catch (failure: unknown) {
    checkError.value = failure
    return false
  } finally {
    setTimeout(() => {
      if (props.wait.state === 'waiting') focusOn('key-check')
    }, 0)
  }
}
const until = computed(() => waitsUntil(props.wait))
// DM-235: "press “Check the key”" only beside the button -- a person with no
// right to it has neither; a machine that waits by itself (`wait_s`) as before
const hint = computed(() => {
  const plain = props.wait.wait_s === null && !props.check
  const kind = props.wait.write ? 'hint_write' : 'hint_read'
  return t(`key.${kind}${plain ? '_plain' : ''}`)
})

// The time of a look, to the second.
function clock(moment: string | null): string {
  if (!moment) return '—'
  return new Intl.DateTimeFormat(locale.value, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(moment))
}
// A link only of an `https` address; anything else the box wrote is neither a
// link nor a text on the page (DM-210).
const page = computed(() => httpsPage(props.wait.page))
// the repository's own name, as GitHub shows it on its page of keys
const repoName = computed(
  () =>
    props.wait.repo
      .replace(/\.git$/, '')
      .split(/[/:]/)
      .pop() ?? '',
)
const look = computed(
  () => ({ waiting: '', granted: 'ok', not_granted: 'err', ended: 'mu' })[props.wait.state],
)
const ring = computed(
  () => ({ waiting: 'half', granted: 'ok', not_granted: 'bad', ended: 'mu' })[props.wait.state],
)
// A run that waited for nobody and is red without access: a machine before
// v0.1.34, or an automatic update (DM-377).
const noWait = computed(
  () => props.wait.state === 'not_granted' && (props.wait.reason ?? '').endsWith('no-access'),
)
const minutesLeft = computed(() => {
  if (!until.value) return null
  return Math.max(0, Math.round((new Date(until.value).getTime() - Date.now()) / 60000))
})
</script>

<template>
  <section ref="root" class="hint-note" :class="look" data-test="key-wait">
    <span class="st" :class="ring"></span>
    <div>
      <!-- changed by DM-246, the board "Установка": the repository in the
           title, what to do in one line, the page named by its repository -->
      <h2 class="kw-title" data-test="key-title">
        <template v-if="wait.state === 'waiting'"
          >{{ t('key.need') }}
          <code class="mono" data-test="key-repo">{{ wait.repo }}</code></template
        >
        <template v-else>{{ t(`key.state.${wait.state}`) }}</template>
      </h2>
      <span v-if="wait.state === 'waiting'" class="mu" data-test="key-hint">{{ hint }}</span>
      <span v-if="wait.write && wait.why" class="mu" data-test="key-why">{{ wait.why }}</span>
      <div class="link">
        <code :id="`key-${wait.run_id}`" data-test="key-key">{{ wait.key }}</code>
        <CopyButton
          :text="wait.key"
          :target="`key-${wait.run_id}`"
          :label="t('key.copy')"
          test-id="key-copy"
        />
      </div>
      <div class="line">
        <a
          v-if="page"
          class="btn main"
          :href="page"
          target="_blank"
          rel="noopener noreferrer"
          data-test="key-page"
          >{{ t('key.page', { repo: repoName }) }}</a
        >
        <LiveButton
          v-if="check && wait.state === 'waiting'"
          :act="looked"
          :busy="t('key.checking')"
          test-id="key-check"
          >{{ t('key.check') }}</LiveButton
        >
        <template v-if="wait.state === 'waiting' && wait.wait_s !== null">
          <span v-if="until" class="mu" data-test="key-until"
            >{{ t('key.until') }}
            <time :datetime="until">{{ dayAndTime(until, t, locale) }}</time>
            <template v-if="minutesLeft !== null">
              · {{ t('key.left', { n: minutesLeft }) }}</template
            ></span
          >
        </template>
        <span v-if="noWait" class="mu" data-test="key-no-wait">{{ t('key.no_wait') }}</span>
      </div>
      <!-- DM-252 (the machine's DM-247): the live line of the looks -->
      <span
        v-if="wait.state === 'waiting' && wait.attempt"
        class="mu look"
        role="status"
        data-test="key-attempt"
      >
        <span class="cdot" :class="wait.attempt.result === 'access' ? 'ok' : 'warn'"></span>
        <template v-if="wait.attempt.result === 'access'">{{ t('key.granted_now') }}</template>
        <template v-else-if="wait.attempt.next_s === null">{{
          t('key.refused', { at: clock(wait.attempt.at), answer: wait.attempt.answer ?? '—' })
        }}</template>
        <template v-else>{{
          t('key.attempt', {
            every: Math.round(wait.attempt.next_s ?? 0),
            at: clock(wait.attempt.at),
            answer: wait.attempt.answer ?? '—',
          })
        }}</template>
      </span>
      <span v-if="unheard" class="mu look" role="status" data-test="key-unheard">
        <span class="cdot warn"></span>{{ unheard }}
      </span>
      <ApiErrorNote v-if="checkError" :error="checkError" />
      <span v-if="wait.state === 'waiting' && wait.again" class="mu" data-test="key-again">{{
        t('key.again')
      }}</span>
      <span v-if="wait.state === 'not_granted' && wait.reason" class="mu" data-test="key-reason">
        {{ wait.reason }}
      </span>
      <RouterLink
        v-if="serverId"
        :to="{ name: 'run', params: { serverId, runId: wait.run_id } }"
        data-test="key-run"
        >{{ t('key.run') }}</RouterLink
      >
    </div>
  </section>
</template>

<style scoped>
.link code {
  white-space: pre-wrap;
  word-break: break-all;
}
.kw-title {
  margin: 0;
  font-size: 12px;
  font-weight: 500;
  color: var(--hi);
}
/* changed by DM-235: the basis is its size -- in the note's column the
   common `.st` (flex 0 0 10px) made it 16x10 */
.hint-note .st {
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  margin-top: 3px;
}
.look {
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
</style>
