<script setup lang="ts">
// DM-344: the product's card at the top of the server's page, by the approved
// mock-up ("Server page", "Update 1", "Update 4"): its stack, the version
// that runs, large, and one line -- up to date, a newer one out, the update
// going (its step in words), done, or stopped with "nothing changed" and the
// reason in one phrase. One "Update": while an update is queued or going it
// shows how far it is and queues nothing. The certificate, the disk and the
// memory in a row beneath (the slot).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import CopyForAi from './CopyForAi.vue'
import { stepNow, type Going, type Result } from '../updates'
import { stepWord } from '../words'

const props = defineProps<{
  name: string
  running: string | null
  newer: string | null
  going: Going | null
  // the last update the history has: how it ended, from and to what
  last: { result: Result; to: string | null; reason: string | null; when: string } | null
  mayUpdate: boolean
  mayRollBack: boolean
  ai: () => Promise<string>
}>()
const emit = defineEmits<{
  update: []
  rollback: []
  watch: []
  again: []
  // DM-344: "Add the setting" -- the passport's tab, the block of the part
  setting: [stack: string | null]
}>()
const { t, locale } = useI18n()

const now = computed(() => (props.going ? stepNow(props.going.steps) : null))
const goes = computed(() => props.going !== null && props.going.result === null)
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
  <section class="product box" :class="look" data-test="product-card">
    <div class="top">
      <div class="main">
        <p class="mu name" data-test="product-name">{{ name }}</p>
        <!-- the update going: from and to -->
        <template v-if="look === 'going' && going">
          <p class="v" data-test="product-version">{{ going.from ?? '—' }} → {{ going.to }}</p>
          <p class="line ac" data-test="product-going">
            {{ t('update.card_going') }}
            <template v-if="now">
              · {{ t('update.card_step', { n: now.at }) }} ·
              {{ stepWord(now.name, locale) }}</template
            >
            <template v-else> · {{ t('update.waits') }}</template>
          </p>
        </template>
        <template v-else-if="look === 'stopped'">
          <p class="v stop" data-test="product-stopped">
            {{ t('update.stopped', { to: going?.to ?? last?.to ?? '' }) }}
          </p>
          <p class="line" data-test="product-nothing-changed">
            {{ t('update.nothing_changed', { version: running ?? '' }) }}
          </p>
          <p v-if="last?.reason && !going" class="line err" data-test="product-reason">
            {{ last.reason }}
          </p>
        </template>
        <template v-else>
          <p class="v" data-test="product-version">{{ running ?? t('fleet.no_data') }}</p>
          <p v-if="look === 'done'" class="line ok" data-test="product-done">
            ✓ {{ t('update.done') }}
          </p>
          <p v-else-if="look === 'nothing'" class="line ok" data-test="product-nothing-new">
            {{ t('update.nothing_new', { version: running ?? '' }) }}
          </p>
          <p v-else-if="newer" class="line ac" data-test="product-newer">
            {{ t('update.is_out', { version: newer }) }}
          </p>
          <p v-else class="line ok" data-test="product-up-to-date">
            {{ t('update.up_to_date') }}
          </p>
        </template>
      </div>
      <div class="buttons">
        <button
          v-if="look === 'going'"
          type="button"
          class="btn"
          data-test="product-watch"
          @click="emit('watch')"
        >
          {{ t('update.watch') }}
        </button>
        <template v-else>
          <button
            v-if="mayRollBack"
            type="button"
            class="btn"
            data-test="button-rollback"
            @click="emit('rollback')"
          >
            {{ t('update.roll_back') }}
          </button>
          <button
            v-if="look === 'stopped'"
            type="button"
            class="btn main"
            data-test="product-add-setting"
            @click="emit('setting', ended?.stack ?? null)"
          >
            {{ t('update.add_setting') }}
          </button>
          <button
            v-if="mayUpdate && look === 'stopped'"
            type="button"
            class="btn"
            data-test="product-again"
            @click="emit('again')"
          >
            {{ t('update.again') }}
          </button>
          <CopyForAi v-if="look === 'stopped'" :load="ai" />
          <button
            v-if="mayUpdate && look !== 'stopped'"
            type="button"
            class="btn main"
            :data-test="`button-update-${name}`"
            @click="emit('update')"
          >
            {{ t('update.open') }}
          </button>
        </template>
      </div>
    </div>
    <slot />
  </section>
</template>

<style scoped>
.product .top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.product .name {
  margin: 0;
}
.product .v {
  font-size: 34px;
  font-weight: 700;
  color: var(--hi);
  margin: 2px 0;
}
.product .v.stop {
  font-size: 24px;
}
.product .line {
  margin: 0;
}
.product .ac {
  color: var(--ac);
}
.product .ok {
  color: var(--ok);
}
.product .err {
  color: var(--err);
}
.product.done {
  background: var(--ok-bg);
}
.product.stopped {
  background: var(--err-bg);
  border-color: var(--err-line);
}
.product .buttons {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
</style>
