<script setup lang="ts">
import CopyButton from './CopyButton.vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { httpsPage, waitsUntil, type KeyWait } from '../run'
import { dayAndTime } from '../when'

// A run waiting for a key to a repository (DM-159): the public key -- no
// secret, shown to everybody who sees the server -- the page of the
// repository's deploy keys when the machine named one (a GitHub address), with
// which rights, until when; and how it stands. The box goes on by itself once
// the key works: nothing here sends anything. With `serverId` (the card) it
// leads to its run as well. Changed by DM-221: the mockup
// "Ожидание ключа" the owner approved -- a note in the colour of its state,
// the key in its frame with "copy", the page as the main button.
const props = defineProps<{ wait: KeyWait; serverId?: string }>()
const { t, locale } = useI18n()
const until = computed(() => waitsUntil(props.wait))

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
const minutesLeft = computed(() => {
  if (!until.value) return null
  return Math.max(0, Math.round((new Date(until.value).getTime() - Date.now()) / 60000))
})
</script>

<template>
  <section class="hint-note" :class="look" data-test="key-wait">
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
      <span v-if="wait.state === 'waiting'" class="mu" data-test="key-hint">{{
        wait.write ? t('key.hint_write') : t('key.hint_read')
      }}</span>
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
        <template v-if="wait.state === 'waiting'">
          <span v-if="until" class="mu" data-test="key-until"
            >{{ t('key.until') }}
            <time :datetime="until">{{ dayAndTime(until, t, locale) }}</time>
            <template v-if="minutesLeft !== null">
              · {{ t('key.left', { n: minutesLeft }) }}</template
            ></span
          >
          <span v-else class="mu" data-test="key-no-wait">{{ t('key.no_wait') }}</span>
        </template>
      </div>
      <!-- DM-252 (the machine's DM-247): the live line of the looks -->
      <span v-if="wait.state === 'waiting' && wait.attempt" class="mu look" data-test="key-attempt">
        <span class="cdot" :class="wait.attempt.result === 'access' ? 'ok' : 'warn'"></span>
        <template v-if="wait.attempt.result === 'access'">{{ t('key.granted_now') }}</template>
        <template v-else>{{
          t('key.attempt', {
            every: Math.round(wait.attempt.next_s ?? 0),
            at: clock(wait.attempt.at),
            answer: wait.attempt.answer ?? '—',
          })
        }}</template>
      </span>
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
  font-size: 14px;
  font-weight: 500;
  color: var(--hi);
}
.hint-note .st {
  width: 16px;
  height: 16px;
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
