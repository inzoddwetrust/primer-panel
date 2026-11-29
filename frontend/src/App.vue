<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import MainMenu from './components/MainMenu.vue'

// The page's frame (changed by DM-221): the canvas' top bar -- the mark and
// the name, the tabs, the person -- over the route's page.
defineProps<{ error: string | null }>()
const { t } = useI18n()
// The sign-in has no tabs and no person: the canvas' board "Вход".
const route = useRoute()
// (no router when the configuration did not read: the page is its error)
const bare = computed(() => route?.name === 'login')
</script>

<template>
  <div class="app p">
    <header class="top" :class="{ bare }">
      <div class="logo">
        <span class="dot" role="img" :aria-label="t('title')" data-test="logo"></span>
        <span data-test="title">{{ t('title') }}</span>
      </div>
      <MainMenu v-if="!error && !bare" />
    </header>
    <div v-if="error" class="wrap">
      <p role="alert" class="note" data-test="config-error">{{ t('config_error') }}</p>
      <!-- changed by DM-229: the reason is the code's words -- in the details -->
      <details>
        <summary>{{ t('config_details') }}</summary>
        <pre data-test="config-reason">{{ error }}</pre>
      </details>
    </div>
    <RouterView v-else />
  </div>
</template>

<style scoped>
.bare {
  background: none;
  border-bottom: none;
  justify-content: center;
  padding-top: 72px;
}
.bare .logo {
  font-size: 20px;
}
/* Colors, fonts and the logo come only from the theme's custom properties
   (src/theme.css): no literal here. */
.app :focus-visible {
  outline: 2px solid var(--color-brand-primary);
  outline-offset: 2px;
}
</style>
