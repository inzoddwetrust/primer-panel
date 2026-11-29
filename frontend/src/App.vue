<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import MainMenu from './components/MainMenu.vue'

// The page's frame (changed by DM-221): the canvas' top bar -- the mark and
// the name, the tabs, the person -- over the route's page.
defineProps<{ error: string | null }>()
const { t } = useI18n()
</script>

<template>
  <div class="app p">
    <header class="top">
      <div class="logo">
        <span class="dot" role="img" :aria-label="t('title')" data-test="logo"></span>
        <span data-test="title">{{ t('title') }}</span>
      </div>
      <MainMenu v-if="!error" />
    </header>
    <div v-if="error" class="wrap">
      <p role="alert" class="note" data-test="config-error">{{ t('config_error') }} {{ error }}</p>
    </div>
    <RouterView v-else />
  </div>
</template>

<style scoped>
/* Colors, fonts and the logo come only from the theme's custom properties
   (src/theme.css): no literal here. */
.app :focus-visible {
  outline: 2px solid var(--color-brand-primary);
  outline-offset: 2px;
}
</style>
