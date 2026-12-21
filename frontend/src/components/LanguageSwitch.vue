<script setup lang="ts">
// The person's language (the owner's word 21.12): one button a language the
// Panel speaks, the chosen one marked; pressed, the page speaks it at once
// and the browser keeps the choice (./texts). Each language is named in
// itself, whatever the page speaks now.
import { useI18n } from 'vue-i18n'
import { chooseLanguage } from '../i18n'
import { LANGUAGES } from '../texts'

const { t, locale } = useI18n({ useScope: 'global' })

function choose(code: string): void {
  chooseLanguage(locale, code)
  document.title = t('title')
}
</script>

<template>
  <div class="lang" role="group" :aria-label="t('lang.choose')" data-test="language">
    <button
      v-for="code in LANGUAGES"
      :key="code"
      type="button"
      :class="{ on: locale === code }"
      :aria-pressed="locale === code"
      :lang="code"
      :title="t(`lang.${code}`)"
      :data-test="`language-${code}`"
      @click="choose(code)"
    >
      {{ code.toUpperCase() }}
    </button>
  </div>
</template>

<style scoped>
.lang {
  display: inline-flex;
  flex: none;
  margin-left: auto;
  border: 1px solid var(--bd);
  border-radius: 10px;
  overflow: hidden;
}
.lang button {
  height: 32px;
  min-width: 40px;
  padding: 0 10px;
  border: none;
  background: transparent;
  color: var(--mu);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.lang button:hover {
  color: var(--hi);
}
.lang button.on {
  background: var(--sf2);
  color: var(--hi);
}
</style>
