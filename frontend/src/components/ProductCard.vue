<script setup lang="ts">
// The product's card at the top of the server's page, the approved mock-up
// word for word in its look ("Server page", "Update 1", "Update 4"; FIX
// DM-344): the product's stack as the server names it, the version that runs,
// large, and one line -- up to date, a newer one out, the update going (its
// step in words), done, or stopped with "nothing changed" and the reason in
// one phrase. One "Update": while an update is queued or going it shows how
// far it is and queues nothing. The certificate, the disk and the memory
// beside the version (the slot), while nothing goes.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import CopyForAi from './CopyForAi.vue'
import { progressOf, stepNow, type Going, type Result } from '../updates'
import { stepWord } from '../words'

const props = defineProps<{
  name: string
  running: string | null
  newer: string | null
  going: Going | null
  // the last update the history has: how it ended, from and to what
  last: { result: Result; to: string | null; reason: string | null; when: string } | null
  // how long ago the update ended and how long it took, in words
  doneNote?: string | null
  // when the version that runs was put, in words; null -- not known
  since: string | null
  mayUpdate: boolean
  mayRollBack: boolean
  // DM-235 (delivery 2a): false -- a commit runs and the releases' dates are
  // not known: neither "out" nor "up to date", only when it was installed
  compared?: boolean
  ai: () => Promise<string>
}>()
const emit = defineEmits<{
  update: []
  rollback: []
  watch: []
  again: []
  // "Add the setting" -- the passport's tab, the block of the part
  setting: [stack: string | null]
}>()
const { t, locale } = useI18n()

const now = computed(() => (props.going ? stepNow(props.going.steps) : null))
const progress = computed(() => (props.going ? progressOf(props.going.steps) : null))
const goes = computed(() => props.going !== null && props.going.result === null)
const ended_ = computed(() => props.doneNote ?? null)
const ended = computed(() => props.going?.result ?? props.last?.result ?? null)
const look = computed(() => {
  if (goes.value) return 'going'
  if (ended.value?.look === 'stopped') return 'stopped'
  if (props.going?.result) return props.going.result.look === 'done' ? 'done' : 'nothing'
  // the last update of the history found nothing new: said so (v0.1.31)
  if (props.last?.result.look === 'nothing') return 'nothing'
  return 'still'
})
</script>

<template>
  <section class="pcard" :class="look" data-test="product-card">
    <div class="id">
      <span class="nm" data-test="product-name">{{ name }}</span>
      <!-- the update going: from and to -->
      <template v-if="look === 'going' && going">
        <span class="ver" data-test="product-version"
          >{{ going.from ?? '—' }}<template v-if="going.to"> → {{ going.to }}</template></span
        >
        <span class="say ac" data-test="product-going">
          {{ t('update.card_going') }}
          <template v-if="now">
            ·
            {{
              now.of
                ? t('update.card_step_of', { n: now.at, of: now.of })
                : t('update.card_step', { n: now.at })
            }}
            · {{ stepWord(now.name, locale) }}</template
          >
          <template v-else> · {{ t('update.waits') }}</template>
        </span>
      </template>
      <template v-else-if="look === 'stopped'">
        <span class="ver" data-test="product-stopped">{{
          (going?.to ?? last?.to)
            ? t('update.stopped', { to: going?.to ?? last?.to ?? '' })
            : t('update.stopped_plain')
        }}</span>
        <span class="still" data-test="product-nothing-changed">{{
          t('update.nothing_changed', { version: running ?? '' })
        }}</span>
        <span v-if="last?.reason && !going" class="why" data-test="product-reason">{{
          last.reason
        }}</span>
      </template>
      <template v-else>
        <span class="ver" data-test="product-version">{{ running ?? t('fleet.no_data') }}</span>
        <span v-if="look === 'done'" class="say strong" data-test="product-done"
          >✓ {{ t('update.done') }}{{ ended_ ? ` ${ended_}` : '' }}</span
        >
        <span v-else-if="look === 'nothing'" class="say" data-test="product-nothing-new">{{
          t('update.nothing_new', { version: running ?? '' })
        }}</span>
        <span v-else-if="newer" class="say ac" data-test="product-newer">{{
          t('update.is_out', { version: newer })
        }}</span>
        <span v-else-if="compared === false" class="say" data-test="product-installed">{{
          since ? t('update.installed_alone', { when: since }) : ''
        }}</span>
        <span v-else class="say" data-test="product-up-to-date"
          >{{ t('update.up_to_date')
          }}<template v-if="since"> · {{ t('update.installed', { when: since }) }}</template></span
        >
      </template>
    </div>
    <slot v-if="look === 'still' || look === 'nothing'" />
    <div class="do">
      <button
        v-if="look === 'going'"
        type="button"
        class="btn lg"
        data-test="product-watch"
        @click="emit('watch')"
      >
        {{ t('update.watch') }}
      </button>
      <template v-else-if="look === 'stopped'">
        <button
          type="button"
          class="btn md main"
          data-test="product-add-setting"
          @click="emit('setting', ended?.stack ?? null)"
        >
          {{ t('update.add_setting') }}
        </button>
        <button
          v-if="mayUpdate"
          type="button"
          class="btn md"
          data-test="product-again"
          @click="emit('again')"
        >
          {{ t('update.again') }}
        </button>
        <CopyForAi :load="ai" />
        <button
          v-if="mayRollBack"
          type="button"
          class="btn md"
          data-test="button-rollback"
          @click="emit('rollback')"
        >
          {{ t('update.roll_back') }}
        </button>
      </template>
      <template v-else>
        <button
          v-if="mayRollBack"
          type="button"
          class="btn"
          :class="look === 'done' ? 'lg' : 'xl'"
          data-test="button-rollback"
          @click="emit('rollback')"
        >
          {{ t('update.roll_back') }}
        </button>
        <button
          v-if="mayUpdate && look !== 'done'"
          type="button"
          class="btn xl main"
          :data-test="`button-update-${name}`"
          @click="emit('update')"
        >
          {{ newer ? t('update.open') : t('update.open_more') }}
        </button>
      </template>
    </div>
    <div
      v-if="look === 'going'"
      class="bar"
      :class="{ unsure: progress === null }"
      role="progressbar"
      :aria-label="t('update.card_going')"
      :aria-valuenow="progress === null ? undefined : Math.round(progress * 100)"
      data-test="product-bar"
    >
      <i :style="progress === null ? undefined : { width: `${Math.round(progress * 100)}%` }"></i>
    </div>
  </section>
</template>

<style scoped>
.pcard.stopped .do :deep(.btn) {
  height: 48px;
  padding: 0 22px;
  border-radius: 8px;
}
</style>
