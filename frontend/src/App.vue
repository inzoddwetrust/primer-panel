<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import LanguageSwitch from './components/LanguageSwitch.vue'
import MainMenu from './components/MainMenu.vue'

// The page's frame: the top bar -- the name, the sections, the person -- over
// the route's page. Changed by FIX DM-344: the bar of the approved mock-up,
// the name alone, no mark.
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
      <span class="logo" data-test="title">{{ t('title') }}</span>
      <MainMenu v-if="!error && !bare" />
      <LanguageSwitch />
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
  font-size: 26px;
}
</style>
