<script setup lang="ts">
// The warnings of a stack (DM-338, protocol 1.19): the lines its /health says,
// in the service's own words, as long as it says them; not known -- it did
// not answer -- said so, never as "no warnings". Nothing when the box says
// none, or says nothing of them. Changed by FIX DM-344: the yellow strip of
// the mock-up -- "<stack> says", the stack as the server names it, an icon,
// and the way to the stack's block of the passport.
import { useI18n } from 'vue-i18n'
import type { Warned } from '../fleet'

defineProps<{ warned: Warned | null; stack: string; serverId: string }>()
const { t } = useI18n()
</script>

<template>
  <section
    v-if="warned && (!warned.known || warned.lines.length)"
    class="strip"
    role="alert"
    :data-test="`warnings-${stack}`"
  >
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M12 3.5 2.5 20h19L12 3.5z" />
      <path d="M12 10v4.5M12 17.4v.1" />
    </svg>
    <div class="t">
      <strong>{{ t('warned.says', { stack }) }}</strong>
      <span v-if="!warned.known" data-test="warnings-unknown">{{ t('warned.unknown') }}</span>
      <template v-else>
        <span v-for="line in warned.lines" :key="line" data-test="warning">{{ line }}</span>
      </template>
    </div>
    <RouterLink
      :to="{ name: 'server', params: { serverId }, query: { tab: 'passport', part: stack } }"
      :data-test="`warnings-open-${stack}`"
      >{{ t('warned.open') }}</RouterLink
    >
  </section>
</template>
