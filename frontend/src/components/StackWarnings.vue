<script setup lang="ts">
// The warnings of a stack (DM-338, protocol 1.19): the lines its /health says,
// large, in the service's own words, as long as it says them; not known -- it
// did not answer -- said so, never as "no warnings". Nothing when the box
// says none, or says nothing of them.
import { useI18n } from 'vue-i18n'
import type { Warned } from '../fleet'

defineProps<{ warned: Warned | null; stack: string }>()
const { t } = useI18n()
</script>

<template>
  <div
    v-if="warned && (!warned.known || warned.lines.length)"
    class="hint-note warn warned"
    role="alert"
    :data-test="`warnings-${stack}`"
  >
    <p v-if="!warned.known" data-test="warnings-unknown">{{ t('warned.unknown') }}</p>
    <template v-else>
      <b>{{ t('warned.title') }}</b>
      <p v-for="line in warned.lines" :key="line" data-test="warning">{{ line }}</p>
    </template>
  </div>
</template>

<style scoped>
.warned {
  margin: 4px 0 8px 22px;
  font-size: 15px;
}
.warned p {
  margin: 4px 0 0;
}
</style>
